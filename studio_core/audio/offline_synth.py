"""Offline Multi-Instrument Physical/Wavetable Synthesizer & Mixing Bus (MIT Clean-Room).

Pure `numpy` + `scipy` deterministic audio rendering engine:
1. Multi-timbre synthesis across Chords, Bass, Drums (5-lane 16-step groove + swing), Arp, and Lead.
2. Unconditionally pole-stable RBJ 3-Band Biquad EQ (Low Shelf / Mid Peak / High Shelf).
3. Kick-triggered sidechain ducking envelope with smooth attack & exponential musical release.
4. Vectorized Schroeder-Moorer stereo damped comb + allpass algorithmic reverb.
5. Game Loop Mode: circular event spillover + raised-cosine loop crossfade + zero-crossing alignment,
   plus synchronized `Calm` / `Tension` / `Combat` adaptive vertical stems.
"""

from __future__ import annotations

import math
import os
from contextlib import ExitStack
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf
from scipy import signal

from ..models import SectionSpec, TrackMixSpec, WishBlueprint
from ..safe_fs import directory_session, write_session_file
from .vocal_guide import synthesize_vocal_guide_stem

DEFAULT_SAMPLE_RATE = 44100


def midi_to_hz(midi_pitch: float) -> float:
    return float(440.0 * (2.0 ** ((float(midi_pitch) - 69.0) / 12.0)))


def db_to_linear(db_val: float) -> float:
    return float(10.0 ** (float(db_val) / 20.0))


# ---------------------------------------------------------------------------
# 1. RBJ Biquad Filter Bank (Minimum-Phase, Pole-Stable)
# ---------------------------------------------------------------------------


def rbj_low_shelf_sos(freq_hz: float, gain_db: float, sr: int, slope: float = 1.0) -> np.ndarray:
    gain_clamped = float(np.clip(gain_db, -15.0, 15.0))
    if abs(gain_clamped) < 1e-4:
        return np.array([[1.0, 0.0, 0.0, 1.0, 0.0, 0.0]], dtype=np.float64)
    f0 = float(np.clip(freq_hz, 16.0, 0.46 * sr))
    a_amp = 10.0 ** (gain_clamped / 40.0)
    w0 = 2.0 * math.pi * f0 / sr
    c = math.cos(w0)
    s = math.sin(w0)
    alpha = (s / 2.0) * math.sqrt(max(1e-6, (a_amp + 1.0 / a_amp) * (1.0 / max(0.2, slope) - 1.0) + 2.0))
    beta = 2.0 * math.sqrt(a_amp) * alpha

    b0 = a_amp * ((a_amp + 1.0) - (a_amp - 1.0) * c + beta)
    b1 = 2.0 * a_amp * ((a_amp - 1.0) - (a_amp + 1.0) * c)
    b2 = a_amp * ((a_amp + 1.0) - (a_amp - 1.0) * c - beta)
    a0 = (a_amp + 1.0) + (a_amp - 1.0) * c + beta
    a1 = -2.0 * ((a_amp - 1.0) + (a_amp + 1.0) * c)
    a2 = (a_amp + 1.0) + (a_amp - 1.0) * c - beta
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def rbj_peaking_sos(freq_hz: float, gain_db: float, q: float, sr: int) -> np.ndarray:
    gain_clamped = float(np.clip(gain_db, -15.0, 15.0))
    if abs(gain_clamped) < 1e-4:
        return np.array([[1.0, 0.0, 0.0, 1.0, 0.0, 0.0]], dtype=np.float64)
    f0 = float(np.clip(freq_hz, 24.0, 0.46 * sr))
    q_val = max(0.2, float(q))
    a_amp = 10.0 ** (gain_clamped / 40.0)
    w0 = 2.0 * math.pi * f0 / sr
    c = math.cos(w0)
    s = math.sin(w0)
    alpha = s / (2.0 * q_val)

    b0 = 1.0 + alpha * a_amp
    b1 = -2.0 * c
    b2 = 1.0 - alpha * a_amp
    a0 = 1.0 + alpha / a_amp
    a1 = -2.0 * c
    a2 = 1.0 - alpha / a_amp
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def rbj_high_shelf_sos(freq_hz: float, gain_db: float, sr: int, slope: float = 1.0) -> np.ndarray:
    gain_clamped = float(np.clip(gain_db, -15.0, 15.0))
    if abs(gain_clamped) < 1e-4:
        return np.array([[1.0, 0.0, 0.0, 1.0, 0.0, 0.0]], dtype=np.float64)
    f0 = float(np.clip(freq_hz, 80.0, 0.46 * sr))
    a_amp = 10.0 ** (gain_clamped / 40.0)
    w0 = 2.0 * math.pi * f0 / sr
    c = math.cos(w0)
    s = math.sin(w0)
    alpha = (s / 2.0) * math.sqrt(max(1e-6, (a_amp + 1.0 / a_amp) * (1.0 / max(0.2, slope) - 1.0) + 2.0))
    beta = 2.0 * math.sqrt(a_amp) * alpha

    b0 = a_amp * ((a_amp + 1.0) + (a_amp - 1.0) * c + beta)
    b1 = -2.0 * a_amp * ((a_amp - 1.0) + (a_amp + 1.0) * c)
    b2 = a_amp * ((a_amp + 1.0) + (a_amp - 1.0) * c - beta)
    a0 = (a_amp + 1.0) - (a_amp - 1.0) * c + beta
    a1 = 2.0 * ((a_amp - 1.0) - (a_amp + 1.0) * c)
    a2 = (a_amp + 1.0) - (a_amp - 1.0) * c - beta
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def rbj_lowpass_sos(freq_hz: float, q: float, sr: int) -> np.ndarray:
    f0 = float(np.clip(freq_hz, 30.0, 0.46 * sr))
    w0 = 2.0 * math.pi * f0 / sr
    c = math.cos(w0)
    alpha = math.sin(w0) / (2.0 * max(0.25, q))
    b0 = (1.0 - c) * 0.5
    b1 = 1.0 - c
    b2 = (1.0 - c) * 0.5
    a0 = 1.0 + alpha
    a1 = -2.0 * c
    a2 = 1.0 - alpha
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def rbj_highpass_sos(freq_hz: float, q: float, sr: int) -> np.ndarray:
    f0 = float(np.clip(freq_hz, 16.0, 0.46 * sr))
    w0 = 2.0 * math.pi * f0 / sr
    c = math.cos(w0)
    alpha = math.sin(w0) / (2.0 * max(0.25, q))
    b0 = (1.0 + c) * 0.5
    b1 = -(1.0 + c)
    b2 = (1.0 + c) * 0.5
    a0 = 1.0 + alpha
    a1 = -2.0 * c
    a2 = 1.0 - alpha
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def rbj_bandpass_sos(freq_hz: float, q: float, sr: int) -> np.ndarray:
    f0 = float(np.clip(freq_hz, 40.0, 0.46 * sr))
    w0 = 2.0 * math.pi * f0 / sr
    c = math.cos(w0)
    alpha = math.sin(w0) / (2.0 * max(0.25, q))
    b0 = alpha
    b1 = 0.0
    b2 = -alpha
    a0 = 1.0 + alpha
    a1 = -2.0 * c
    a2 = 1.0 - alpha
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def design_three_band_eq_sos(
    sr: int,
    low_db: float = 0.0,
    mid_db: float = 0.0,
    high_db: float = 0.0,
) -> np.ndarray:
    """Builds a 3-section RBJ Biquad cascade (160Hz Low Shelf, 1.1kHz Bell, 5.2kHz High Shelf)."""
    s_low = rbj_low_shelf_sos(160.0, low_db, sr)
    s_mid = rbj_peaking_sos(1100.0, mid_db, 0.85, sr)
    s_high = rbj_high_shelf_sos(5200.0, high_db, sr)
    return np.vstack([s_low, s_mid, s_high])


def verify_sos_pole_stability(sos: np.ndarray) -> bool:
    """Confirms every biquad section has poles strictly inside the unit circle (`|z| < 1.0`)."""
    for row in sos:
        roots = np.roots([row[3], row[4], row[5]])
        if np.any(np.abs(roots) >= 0.999999):
            return False
    return True


def apply_three_band_eq(
    stereo: np.ndarray,
    sr: int,
    low_db: float = 0.0,
    mid_db: float = 0.0,
    high_db: float = 0.0,
) -> np.ndarray:
    if abs(low_db) < 1e-3 and abs(mid_db) < 1e-3 and abs(high_db) < 1e-3:
        return stereo
    sos = design_three_band_eq_sos(sr, low_db=low_db, mid_db=mid_db, high_db=high_db)
    return signal.sosfilt(sos, stereo, axis=0).astype(np.float64)


# ---------------------------------------------------------------------------
# 2. Kick Sidechain Ducking & Stereo Algorithmic Reverb
# ---------------------------------------------------------------------------


def build_kick_sidechain_envelope(
    total_samples: int,
    kick_onsets_samples: list[int],
    sr: int,
    duck_amount: float,
) -> np.ndarray:
    """Generates a smooth attack + musical exponential release sidechain gain curve."""
    depth = float(np.clip(duck_amount, 0.0, 1.0)) * 0.72
    if depth <= 1e-4 or not kick_onsets_samples:
        return np.ones(total_samples, dtype=np.float64)

    att_n = max(8, int(sr * 0.005))     # 5 ms fast click-free attack
    rel_n = max(64, int(sr * 0.165))    # 165 ms musical pocket recovery
    att_curve = np.linspace(0.0, 1.0, att_n, endpoint=False, dtype=np.float64)
    t_rel = np.linspace(0.0, 1.0, rel_n, dtype=np.float64)
    rel_curve = np.exp(-4.2 * t_rel)
    kernel = np.concatenate([att_curve, rel_curve])
    k_len = len(kernel)

    reduction = np.zeros(total_samples, dtype=np.float64)
    for onset in kick_onsets_samples:
        if onset < 0 or onset >= total_samples:
            continue
        end = min(total_samples, onset + k_len)
        seg_len = end - onset
        reduction[onset:end] = np.maximum(reduction[onset:end], depth * kernel[:seg_len])

    return 1.0 - reduction


def apply_sidechain_ducking(
    stereo: np.ndarray,
    kick_onsets_samples: list[int],
    sr: int,
    duck_amount: float,
) -> np.ndarray:
    if duck_amount <= 1e-4 or not kick_onsets_samples:
        return stereo
    env = build_kick_sidechain_envelope(stereo.shape[0], kick_onsets_samples, sr, duck_amount)
    return stereo * env[:, None]


@lru_cache(maxsize=16)
def _build_reverb_ir_pair(sr: int, room_decay_milli: int) -> tuple[np.ndarray, np.ndarray]:
    """Builds exact LTI stereo Schroeder-Moorer damped-comb + allpass impulse responses."""
    room_decay = float(np.clip(room_decay_milli / 1000.0, 0.1, 0.92))
    dm = 0.34
    n_ir = max(256, int(sr * 1.45))

    def _comb_ir(delay_s: int) -> np.ndarray:
        d = max(4, delay_s)
        acc = np.zeros(n_ir, dtype=np.float64)
        pulse = np.zeros(n_ir, dtype=np.float64)
        pulse[0] = 1.0
        acc[0] = 1.0
        b_lp = np.array([1.0 - dm], dtype=np.float64)
        a_lp = np.array([1.0, -dm], dtype=np.float64)
        for _ in range(1, (n_ir // d) + 1):
            shifted = np.zeros(n_ir, dtype=np.float64)
            shifted[d:] = pulse[:-d]
            pulse = signal.lfilter(b_lp, a_lp, shifted) * room_decay
            if float(np.max(np.abs(pulse))) < 1e-5:
                break
            acc += pulse
        return acc

    def _apply_sparse_allpass(ir: np.ndarray, delay_s: int, g: float = 0.68) -> np.ndarray:
        d = max(3, delay_s)
        out = -g * ir
        scale = 1.0 - g * g
        k = 1
        while k * d < n_ir:
            amp = scale * (g ** (k - 1))
            if abs(amp) < 1e-5:
                break
            shift = k * d
            out[shift:] += amp * ir[:-shift]
            k += 1
        return out

    comb_ms_l = (29.7, 37.1, 41.1, 43.7)
    comb_ms_r = (30.3, 37.8, 41.7, 44.4)
    ir_l = sum(_comb_ir(int(sr * ms * 0.001)) for ms in comb_ms_l) * 0.25
    ir_r = sum(_comb_ir(int(sr * ms * 0.001)) for ms in comb_ms_r) * 0.25

    for ap_ms in (5.1, 1.7):
        ir_l = _apply_sparse_allpass(ir_l, int(sr * ap_ms * 0.001), g=0.68)
        ir_r = _apply_sparse_allpass(ir_r, int(sr * (ap_ms + 0.25) * 0.001), g=0.68)

    return ir_l, ir_r


def apply_stereo_reverb(
    stereo: np.ndarray,
    sr: int,
    reverb_send: float = 0.20,
    room_decay: float = 0.76,
) -> np.ndarray:
    """Applies a clean-room Schroeder-Moorer stereo damped comb + allpass reverb via fast FFT convolution."""
    send = float(np.clip(reverb_send, 0.0, 1.0))
    if send <= 1e-3 or stereo.shape[0] < 64:
        return stereo

    n_len = stereo.shape[0]
    mono_in = 0.5 * (stereo[:, 0] + stereo[:, 1])
    predelay = max(1, int(sr * 0.014))
    padded_in = np.pad(mono_in, (predelay, 0))[:n_len]
    hpf = rbj_highpass_sos(190.0, 0.707, sr)
    clean_in = signal.sosfilt(hpf, padded_in)

    ir_l, ir_r = _build_reverb_ir_pair(int(sr), int(round(room_decay * 1000)))
    wet_l = signal.fftconvolve(clean_in, ir_l, mode="full")[:n_len]
    wet_r = signal.fftconvolve(clean_in, ir_r, mode="full")[:n_len]

    wet = np.column_stack([wet_l, wet_r])
    return stereo * (1.0 - 0.18 * send) + wet * (0.42 * send)


def pan_to_stereo_gains(pan: float) -> tuple[float, float]:
    p = float(np.clip(pan, -1.0, 1.0))
    angle = (p + 1.0) * (math.pi * 0.25)
    return float(math.cos(angle)), float(math.sin(angle))


# ---------------------------------------------------------------------------
# 3. Physical / Wavetable / FM Note & Drum Synthesis Primitives
# ---------------------------------------------------------------------------


def _adsr_envelope(
    n_samples: int,
    sr: int,
    attack_s: float,
    decay_s: float,
    sustain_level: float,
    release_s: float,
) -> np.ndarray:
    if n_samples <= 0:
        return np.zeros(0, dtype=np.float64)
    att = min(n_samples, max(4, int(sr * attack_s)))
    rel = min(max(4, n_samples - att), max(8, int(sr * release_s)))
    dec = min(max(0, n_samples - att - rel), int(sr * decay_s))
    sus = max(0, n_samples - att - dec - rel)

    parts = [np.linspace(0.0, 1.0, att, endpoint=False, dtype=np.float64)]
    if dec > 0:
        parts.append(np.linspace(1.0, sustain_level, dec, endpoint=False, dtype=np.float64))
    if sus > 0:
        parts.append(np.full(sus, sustain_level, dtype=np.float64))
    if rel > 0:
        start_v = sustain_level if (dec > 0 or sus > 0) else 1.0
        parts.append(np.linspace(start_v, 0.0, rel, endpoint=True, dtype=np.float64))
    env = np.concatenate(parts)
    return env[:n_samples]


def _bandlimited_saw(freq: float, t: np.ndarray, sr: int, max_harmonics: int = 18) -> np.ndarray:
    nyq = 0.45 * sr
    out = np.zeros_like(t)
    w = 2.0 * math.pi * freq
    for h in range(1, max_harmonics + 1):
        if freq * h >= nyq:
            break
        sign = 1.0 if (h % 2 == 1) else -1.0
        out += (sign / h) * np.sin(h * w * t)
    return out * 0.62


def _synth_chord_voice(
    freq: float,
    n_samples: int,
    sr: int,
    instrument: str,
    mood_x: float,
) -> tuple[np.ndarray, np.ndarray]:
    t = np.arange(n_samples, dtype=np.float64) / sr
    w = 2.0 * math.pi * freq

    if instrument in ("rhodes_ep", "electric_piano"):
        tine = np.exp(-t * 9.5) * np.sin(7.0 * w * t) * 0.45
        mod = np.exp(-t * 2.8) * np.sin(2.0 * w * t) * (0.55 + 0.45 * mood_x)
        body = np.sin(w * t + mod + tine)
        env = _adsr_envelope(n_samples, sr, 0.006, 0.35, 0.48, 0.12) * np.exp(-t * 0.85)
        pan_lfo = 0.14 * np.sin(2.0 * math.pi * 4.2 * t)
        sig = body * env
        return sig * (0.85 + pan_lfo), sig * (0.85 - pan_lfo)

    if instrument in ("silk_strings", "analog_saw_pad"):
        detune = (0.996, 1.0, 1.004)
        s_l = 0.55 * _bandlimited_saw(freq * detune[0], t, sr, 14) + 0.45 * _bandlimited_saw(freq * detune[1], t, sr, 14)
        s_r = 0.55 * _bandlimited_saw(freq * detune[2], t, sr, 14) + 0.45 * _bandlimited_saw(freq * detune[1], t, sr, 14)
        cutoff = (1600.0 + 2600.0 * mood_x) if instrument == "analog_saw_pad" else (1400.0 + 1800.0 * mood_x)
        lpf = rbj_lowpass_sos(cutoff, 0.85, sr)
        att = 0.085 if instrument == "silk_strings" else 0.045
        env = _adsr_envelope(n_samples, sr, att, 0.25, 0.72, 0.18)
        return signal.sosfilt(lpf, s_l) * env, signal.sosfilt(lpf, s_r) * env

    if instrument == "acoustic_guitar_pad":
        sig = np.zeros_like(t)
        for h, amp in ((1, 1.0), (2, 0.52), (3, 0.30), (4, 0.16), (5, 0.09)):
            if freq * h < 0.45 * sr:
                sig += amp * np.sin(h * w * t) * np.exp(-t * (1.2 + 0.65 * h))
        env = _adsr_envelope(n_samples, sr, 0.005, 0.25, 0.38, 0.12)
        y = sig * env * 0.55
        return y * 0.95, y * 1.05

    # `warm_piano`, `bright_piano_guitar`, and general keyboard fallback
    bright_boost = 1.35 if instrument == "bright_piano_guitar" else (0.85 + 0.35 * mood_x)
    sig = np.zeros_like(t)
    for h, amp in ((1, 1.0), (2, 0.46), (3, 0.24 * bright_boost), (4, 0.13 * bright_boost), (5, 0.07 * bright_boost)):
        if freq * h < 0.45 * sr:
            inharm = math.sqrt(1.0 + 0.00015 * (h * h))
            sig += amp * np.sin(h * inharm * w * t) * np.exp(-t * (0.95 + 0.45 * h))
    env = _adsr_envelope(n_samples, sr, 0.005, 0.30, 0.42, 0.12)
    y = sig * env * 0.56
    return y, y


def _synth_bass_note(freq: float, n_samples: int, sr: int, instrument: str) -> np.ndarray:
    t = np.arange(n_samples, dtype=np.float64) / sr
    w = 2.0 * math.pi * freq

    if instrument == "funky_bass":
        pop_mod = 2.1 * np.exp(-t * 28.0) * np.sin(2.0 * w * t)
        body = np.sin(w * t + pop_mod) + 0.35 * np.sin(2.0 * w * t) * np.exp(-t * 5.0)
        env = _adsr_envelope(n_samples, sr, 0.004, 0.12, 0.62, 0.05)
        return np.tanh(body * 1.35) * env * 0.78

    if instrument in ("rolling_synth_bass", "driving_pick_bass"):
        raw = 0.65 * _bandlimited_saw(freq, t, sr, 12) + 0.45 * np.sin(w * t)
        cutoff = 950.0 if instrument == "rolling_synth_bass" else 1350.0
        filt = signal.sosfilt(rbj_lowpass_sos(cutoff, 1.05, sr), raw)
        env = _adsr_envelope(n_samples, sr, 0.004, 0.10, 0.68, 0.045)
        return np.tanh(filt * 1.45) * env * 0.80

    if instrument in ("deep_cello_pulse", "warm_upright_bass"):
        att = 0.028 if instrument == "deep_cello_pulse" else 0.008
        decay_rate = 1.2 if instrument == "deep_cello_pulse" else 3.2
        raw = np.sin(w * t) + 0.42 * np.sin(2.0 * w * t) * np.exp(-t * decay_rate) + 0.18 * np.sin(3.0 * w * t) * np.exp(-t * (decay_rate * 1.6))
        env = _adsr_envelope(n_samples, sr, att, 0.18, 0.66, 0.07)
        return raw * env * 0.68

    # `smooth_sub_bass` default
    raw = np.sin(w * t) + 0.25 * np.sin(2.0 * w * t) * np.exp(-t * 4.0)
    env = _adsr_envelope(n_samples, sr, 0.008, 0.14, 0.74, 0.06)
    return np.tanh(raw * 1.25) * env * 0.78


def _synth_arp_or_lead_note(
    freq: float,
    n_samples: int,
    sr: int,
    instrument: str,
    is_lead: bool = False,
) -> tuple[np.ndarray, np.ndarray]:
    t = np.arange(n_samples, dtype=np.float64) / sr
    w = 2.0 * math.pi * freq

    if is_lead:
        vib = 0.011 * np.sin(2.0 * math.pi * 5.2 * t) * np.clip((t - 0.09) / 0.12, 0.0, 1.0)
        inst_phase = np.cumsum(np.full(n_samples, freq / sr, dtype=np.float64) * (1.0 + vib)) * 2.0 * math.pi
        raw = 0.72 * np.sin(inst_phase) + 0.26 * np.sin(2.0 * inst_phase) + 0.11 * np.sin(3.0 * inst_phase)
        env = _adsr_envelope(n_samples, sr, 0.015, 0.12, 0.74, 0.08)
        y = raw * env * 0.58
        return y, y

    if instrument in ("celesta_harp_arp", "sparkle_bell_arp", "brass_bell_arp"):
        ratio = 3.5 if "bell" in instrument or "celesta" in instrument else 2.0
        mod = 1.4 * np.exp(-t * 9.0) * np.sin(ratio * w * t)
        sig = np.sin(w * t + mod) * np.exp(-t * 3.8)
        env = _adsr_envelope(n_samples, sr, 0.003, 0.16, 0.28, 0.08)
        y = sig * env * 0.55
        return y * 0.92, y * 1.08

    if instrument == "cyber_pulse_arp":
        sq = np.sign(np.sin(w * t) + 0.25) * 0.5
        filt = signal.sosfilt(rbj_lowpass_sos(min(0.42 * sr, freq * 5.5), 1.1, sr), sq)
        env = _adsr_envelope(n_samples, sr, 0.003, 0.10, 0.42, 0.05)
        y = filt * env * 0.58
        return y * 1.05, y * 0.95

    # `silk_pluck` / `fingerstyle_pluck`
    sig = np.zeros_like(t)
    for h in range(1, 7):
        if freq * h < 0.45 * sr:
            sig += (1.0 / (h ** 1.35)) * np.sin(h * w * t) * np.exp(-t * (2.2 + 0.95 * h))
    env = _adsr_envelope(n_samples, sr, 0.003, 0.15, 0.25, 0.07)
    y = sig * env * 0.56
    return y * 0.96, y * 1.04


def _build_drum_one_shots(sr: int, kit_name: str) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(19840808)
    is_gated = kit_name == "gated_80s_drums"
    is_soft = kit_name == "soft_brush_kit"

    # Kick (~240ms)
    n_k = int(sr * 0.24)
    tk = np.arange(n_k, dtype=np.float64) / sr
    f_inst = 46.0 + (125.0 if not is_soft else 85.0) * np.exp(-tk / 0.026)
    phase_k = 2.0 * math.pi * np.cumsum(f_inst) / sr
    click = 0.28 * np.exp(-tk / 0.0035) * np.sin(2.0 * math.pi * 1400.0 * tk)
    kick = np.tanh((np.sin(phase_k) * np.exp(-tk / 0.115) + click) * (1.15 if is_soft else 1.55)) * (0.68 if is_soft else 0.88)

    # Snare (~220ms or 300ms gated)
    n_s = int(sr * (0.28 if is_gated else 0.20))
    ts = np.arange(n_s, dtype=np.float64) / sr
    tone = np.sin(2.0 * math.pi * (138.0 + 60.0 * np.exp(-ts / 0.018)) * ts) * np.exp(-ts / 0.065)
    noise_s = signal.sosfilt(rbj_bandpass_sos(2100.0, 0.75, sr), rng.standard_normal(n_s))
    snare_env = np.clip(1.25 - (ts / 0.24) ** 2.2, 0.0, 1.0) if is_gated else np.exp(-ts / (0.095 if is_soft else 0.072))
    snare = (0.45 * tone + (0.36 if is_soft else 0.62) * noise_s * snare_env) * (0.55 if is_soft else 0.78)

    # Metallic hi-hat source
    def _hat(dur_s: float, decay_tau: float, amp: float) -> np.ndarray:
        nh = int(sr * dur_s)
        th = np.arange(nh, dtype=np.float64) / sr
        metal = sum(np.sign(np.sin(2.0 * math.pi * f * th)) for f in (317.0, 461.0, 683.0, 947.0, 1321.0)) * 0.12
        air = rng.standard_normal(nh) * 0.65
        hp = signal.sosfilt(rbj_highpass_sos(6200.0, 0.8, sr), metal + air)
        return hp * np.exp(-th / decay_tau) * amp

    chh = _hat(0.065, 0.018, 0.30 if is_soft else 0.42)
    ohh = _hat(0.280, 0.095, 0.34 if is_soft else 0.48)

    # Handclap (~170ms)
    n_c = int(sr * 0.17)
    tc = np.arange(n_c, dtype=np.float64) / sr
    burst = (
        np.exp(-np.maximum(0.0, tc) / 0.006) * (tc >= 0.0)
        + 0.85 * np.exp(-np.maximum(0.0, tc - 0.011) / 0.006) * (tc >= 0.011)
        + 0.80 * np.exp(-np.maximum(0.0, tc - 0.022) / 0.008) * (tc >= 0.022)
        + 0.55 * np.exp(-np.maximum(0.0, tc - 0.024) / 0.068) * (tc >= 0.024)
    )
    clap_noise = signal.sosfilt(rbj_bandpass_sos(1650.0, 0.9, sr), rng.standard_normal(n_c))
    clap = clap_noise * burst * 0.48

    return {"kick": kick, "snare": snare, "chh": chh, "ohh": ohh, "clap": clap}


def _mix_in_mono_hit(buf: np.ndarray, start: int, hit: np.ndarray, gain_l: float, gain_r: float) -> None:
    if start >= buf.shape[0] or start + len(hit) <= 0:
        return
    src_offset = max(0, -start)
    dst_start = max(0, start)
    copy_len = min(len(hit) - src_offset, buf.shape[0] - dst_start)
    if copy_len <= 0:
        return
    seg = hit[src_offset : src_offset + copy_len]
    buf[dst_start : dst_start + copy_len, 0] += seg * gain_l
    buf[dst_start : dst_start + copy_len, 1] += seg * gain_r


def _synthesize_ambience_bed(
    n_samples: int,
    sr: int,
    texture: str,
    loop_lock_samples: int | None = None,
) -> np.ndarray:
    if texture in ("", "none") or n_samples <= 0:
        return np.zeros((n_samples, 2), dtype=np.float64)

    rng = np.random.default_rng(20261207)
    base_len = loop_lock_samples if (loop_lock_samples and loop_lock_samples > 0) else n_samples
    noise_l = rng.standard_normal(base_len)
    noise_r = rng.standard_normal(base_len)
    t = np.arange(base_len, dtype=np.float64) / sr
    dur_s = max(0.5, base_len / sr)

    if texture == "night_rain":
        bp = rbj_bandpass_sos(2400.0, 0.55, sr)
        bed_l = signal.sosfilt(bp, noise_l) * 0.014
        bed_r = signal.sosfilt(bp, noise_r) * 0.014
    elif texture == "ocean_wave":
        lp = rbj_lowpass_sos(750.0, 0.65, sr)
        cycles = max(1, int(round(dur_s * 0.14)))
        swell = 0.55 + 0.45 * np.sin(2.0 * math.pi * cycles * np.arange(base_len) / base_len)
        bed_l = signal.sosfilt(lp, noise_l) * swell * 0.018
        bed_r = signal.sosfilt(lp, noise_r) * swell * 0.018
    else:
        # `vinyl_breeze`: gentle warm tape hiss + soft coastal breeze
        bp = rbj_bandpass_sos(1400.0, 0.50, sr)
        cycles = max(1, int(round(dur_s * 0.20)))
        breeze = 0.65 + 0.35 * np.sin(2.0 * math.pi * cycles * np.arange(base_len) / base_len)
        bed_l = signal.sosfilt(bp, noise_l) * breeze * 0.010
        bed_r = signal.sosfilt(bp, noise_r) * breeze * 0.010

    bed = np.column_stack([bed_l, bed_r])
    if base_len < n_samples:
        reps = int(math.ceil(n_samples / base_len))
        bed = np.tile(bed, (reps, 1))[:n_samples]
    return bed[:n_samples]


# ---------------------------------------------------------------------------
# 4. Full Blueprint Stem & Master Renderer + Seamless Game Loop Engine
# ---------------------------------------------------------------------------


def _find_track_spec(blueprint: WishBlueprint, name: str, default_inst: str) -> TrackMixSpec:
    for t in blueprint.tracks_mix:
        if t.name == name:
            return t
    return TrackMixSpec(name=name, label=name.title(), instrument=default_inst)


def _apply_seamless_loop_fold(
    raw_buf: np.ndarray,
    loop_samples: int,
    xfade_samples: int,
    zero_cross_shift: int = 0,
) -> np.ndarray:
    """Folds spillover reverb/release tail `[L : L+M]` smoothly onto `[0 : M]` and aligns zero-crossing."""
    out = raw_buf[:loop_samples].copy()
    if raw_buf.shape[0] >= loop_samples + xfade_samples and xfade_samples > 64:
        micro_in = min(64, xfade_samples // 4)
        head_ramp = np.linspace(0.0, 1.0, micro_in, dtype=np.float64)[:, None]
        out[:micro_in] *= head_ramp
        tail_fade = (0.5 * (1.0 + np.cos(np.linspace(0.0, math.pi, xfade_samples, dtype=np.float64))))[:, None]
        out[:xfade_samples] += tail_fade * raw_buf[loop_samples : loop_samples + xfade_samples]

    if zero_cross_shift != 0:
        out = np.roll(out, -zero_cross_shift, axis=0)

    # Pin exact stereo zero-crossing over a 12-sample (~0.27ms) micro-collar at the quiet tail seam
    collar = min(12, len(out) // 16)
    if collar >= 4:
        fade_in_c = np.linspace(0.0, 1.0, collar, dtype=np.float64)[:, None]
        fade_out_c = np.linspace(1.0, 0.0, collar, dtype=np.float64)[:, None]
        out[:collar] *= fade_in_c
        out[-collar:] *= fade_out_c
    return out


def find_nearest_upward_zero_crossing(stereo: np.ndarray, search_window: int = 512) -> int:
    """Finds a low-energy upward zero-crossing in the pre-downbeat tail `[L - search_window : L - 16]`."""
    n = len(stereo)
    if n < 64:
        return 0
    start_search = max(1, n - max(64, search_window))
    end_search = max(start_search + 2, n - 16)
    mono = 0.5 * (stereo[:, 0] + stereo[:, 1])
    energy = np.abs(stereo[:, 0]) + np.abs(stereo[:, 1])

    best_idx = start_search
    best_cost = float(energy[start_search])
    for i in range(start_search + 1, end_search):
        cross_bonus = 0.0 if (mono[i - 1] <= 0.0 < mono[i]) else 0.05
        cost = float(energy[i]) + cross_bonus
        if cost < best_cost:
            best_cost = cost
            best_idx = i
    return best_idx


def normalize_and_limit_master(
    stereo: np.ndarray,
    sr: int,
    target_rms_dbfs: float = -15.5,
    ceiling_dbtp: float = -1.1,
    preserve_loop_boundary: bool = False,
) -> np.ndarray:
    """Applies clean bus DC block, musical RMS gain staging, soft knee saturation, and 4x True-Peak ceiling."""
    if stereo.size == 0:
        return stereo

    if preserve_loop_boundary:
        # Periodic FFT DC removal preserves circular loop boundary C1 continuity exactly
        y = stereo - np.mean(stereo, axis=0, keepdims=True)
    else:
        dc_hpf = rbj_highpass_sos(24.0, 0.707, sr)
        y = signal.sosfilt(dc_hpf, stereo, axis=0)

    rms = float(np.sqrt(np.mean(y ** 2)) + 1e-12)
    if rms > 1e-6:
        current_rms_db = 20.0 * math.log10(rms)
        gain_db = float(np.clip(target_rms_dbfs - current_rms_db, -14.0, 16.0))
        y = y * db_to_linear(gain_db)

    # Gentle soft-knee bus saturation above 0.65 linear (~ -3.7 dBFS) keeping dynamics intact
    knee = 0.65
    abs_y = np.abs(y)
    over = np.maximum(0.0, abs_y - knee)
    compressed_mag = np.where(abs_y > knee, knee + (0.94 - knee) * np.tanh(over / (0.94 - knee)), abs_y)
    y = np.sign(y) * compressed_mag

    # Measure 4x oversampled inter-sample True Peak and enforce strict ceiling
    oversampled = signal.resample_poly(y, up=4, down=1, axis=0)
    true_peak = float(np.max(np.abs(oversampled)) + 1e-12)
    ceiling_lin = db_to_linear(ceiling_dbtp)
    if true_peak > ceiling_lin:
        y = y * (ceiling_lin / true_peak)

    return y.astype(np.float64)


def render_blueprint_stems_and_master(
    blueprint: WishBlueprint,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    prefer_edge_tts: bool = False,
    swing_ratio: float = 0.04,
) -> dict[str, Any]:
    """Synthesizes all 5 white-box stems, mixes via EQ/Sidechain/Reverb/Pan, and handles Game Loop continuity."""
    sr = max(8000, int(sample_rate))
    bpm = max(48, int(blueprint.bpm))
    beats_per_bar = int(blueprint.time_sig.split("/")[0]) if "/" in blueprint.time_sig else 4
    sec_per_beat = 60.0 / bpm
    total_bars = max(1, blueprint.total_bars())
    total_beats = float(total_bars * beats_per_bar)
    loop_samples = max(256, int(round(total_beats * sec_per_beat * sr)))

    is_game_loop = bool(blueprint.game_loop_mode)
    xfade_beats = min(2.0, total_beats * 0.25) if is_game_loop else 0.0
    xfade_samples = int(round(xfade_beats * sec_per_beat * sr)) if is_game_loop else 0
    tail_pad_samples = xfade_samples if is_game_loop else int(sr * 0.35)
    render_samples = loop_samples + tail_pad_samples

    # Collect absolute-beat events across sections; natural decay spills into `[loop_samples : render_samples]`
    sections_with_offsets: list[tuple[float, SectionSpec]] = []
    beat_cursor = 0.0
    for sec in blueprint.sections:
        sections_with_offsets.append((beat_cursor, sec))
        beat_cursor += float(sec.bars * beats_per_bar)

    raw_stems: dict[str, np.ndarray] = {
        name: np.zeros((render_samples, 2), dtype=np.float64)
        for name in ("vocal", "chords", "bass", "drums", "arp")
    }
    kick_onsets_samples: list[int] = []

    chords_spec = _find_track_spec(blueprint, "chords", "rhodes_ep")
    bass_spec = _find_track_spec(blueprint, "bass", "funky_bass")
    drums_spec = _find_track_spec(blueprint, "drums", "retro_linn")
    arp_spec = _find_track_spec(blueprint, "arp", "brass_bell_arp")
    vocal_spec = _find_track_spec(blueprint, "vocal", "airy_pop")

    kit = _build_drum_one_shots(sr, drums_spec.instrument)
    max_render_beat = total_beats + xfade_beats + 0.05 if is_game_loop else total_beats + 0.5

    for sec_offset, sec in sections_with_offsets:
        energy_gain = 0.72 + 0.36 * float(sec.energy)

        # 1. Drums (`kick`, `snare`, `chh`, `ohh`, `clap`)
        for bar_i in range(sec.bars):
            for step_i in range(16):
                swing_shift = (swing_ratio * 0.25) if (step_i % 2 == 1) else 0.0
                abs_beat = sec_offset + bar_i * beats_per_bar + step_i * 0.25 + swing_shift
                if abs_beat >= max_render_beat:
                    continue
                s_idx = int(round(abs_beat * sec_per_beat * sr))

                if sec.drum_grid.get("kick", [0] * 16)[step_i % 16]:
                    _mix_in_mono_hit(raw_stems["drums"], s_idx, kit["kick"] * energy_gain, 1.0, 1.0)
                    kick_onsets_samples.append(s_idx)
                if sec.drum_grid.get("snare", [0] * 16)[step_i % 16]:
                    _mix_in_mono_hit(raw_stems["drums"], s_idx, kit["snare"] * energy_gain, 0.96, 1.04)
                if sec.drum_grid.get("clap", [0] * 16)[step_i % 16]:
                    _mix_in_mono_hit(raw_stems["drums"], s_idx, kit["clap"] * energy_gain, 1.06, 0.94)
                if sec.drum_grid.get("chh", [0] * 16)[step_i % 16]:
                    _mix_in_mono_hit(raw_stems["drums"], s_idx, kit["chh"] * energy_gain, 0.82, 1.15)
                if sec.drum_grid.get("ohh", [0] * 16)[step_i % 16]:
                    _mix_in_mono_hit(raw_stems["drums"], s_idx, kit["ohh"] * energy_gain, 0.80, 1.18)

        # 2. Chords (with subtle strum humanization for acoustic guitar)
        is_strum = chords_spec.instrument == "acoustic_guitar_pad"
        for ch_obj in sec.chords:
            c_beat = sec_offset + float(ch_obj.get("beat", 0.0))
            if c_beat >= max_render_beat:
                continue
            c_dur = float(ch_obj.get("duration", 4.0))
            voicing = ch_obj.get("midi_voicing") or [60, 64, 67, 71]
            n_samp = max(32, int(round(c_dur * sec_per_beat * sr)))
            for v_idx, pitch in enumerate(voicing):
                strum_delay = int(v_idx * sr * 0.012) if is_strum else 0
                start_i = int(round(c_beat * sec_per_beat * sr)) + strum_delay
                if start_i >= render_samples:
                    continue
                vl, vr = _synth_chord_voice(
                    midi_to_hz(pitch),
                    min(n_samp, render_samples - start_i),
                    sr,
                    chords_spec.instrument,
                    blueprint.mood_x,
                )
                scale_v = (0.28 / max(1, len(voicing) ** 0.5)) * energy_gain
                raw_stems["chords"][start_i : start_i + len(vl), 0] += vl * scale_v
                raw_stems["chords"][start_i : start_i + len(vr), 1] += vr * scale_v

        # 3. Bass
        for b_note in sec.bass_notes:
            nb = sec_offset + float(b_note.get("beat", 0.0))
            if nb >= max_render_beat:
                continue
            ndur = float(b_note.get("duration", 0.5))
            vel_g = (float(b_note.get("velocity", 92)) / 110.0) * energy_gain
            start_i = int(round(nb * sec_per_beat * sr))
            n_samp = min(render_samples - start_i, max(24, int(round(ndur * sec_per_beat * sr))))
            if n_samp <= 0:
                continue
            b_wave = _synth_bass_note(midi_to_hz(int(b_note.get("pitch", 41))), n_samp, sr, bass_spec.instrument)
            _mix_in_mono_hit(raw_stems["bass"], start_i, b_wave * vel_g * 0.55, 1.0, 1.0)

        # 4. Arp
        for a_note in sec.arp_notes:
            ab = sec_offset + float(a_note.get("beat", 0.0))
            if ab >= max_render_beat:
                continue
            adur = float(a_note.get("duration", 0.25))
            vel_g = (float(a_note.get("velocity", 68)) / 110.0) * energy_gain
            start_i = int(round(ab * sec_per_beat * sr))
            n_samp = min(render_samples - start_i, max(24, int(round(adur * sec_per_beat * sr))))
            if n_samp <= 0:
                continue
            al, ar = _synth_arp_or_lead_note(
                midi_to_hz(int(a_note.get("pitch", 72))),
                n_samp,
                sr,
                arp_spec.instrument,
                is_lead=False,
            )
            raw_stems["arp"][start_i : start_i + len(al), 0] += al * vel_g * 0.42
            raw_stems["arp"][start_i : start_i + len(ar), 1] += ar * vel_g * 0.42

        # 5. Instrumental Lead fallback for sections without vocal tokens (e.g. Intro/Outro or Instrumental mode)
        if not sec.lyric_tokens or blueprint.vocal_gender == "instrumental":
            for m_note in sec.melody_notes:
                mb = sec_offset + float(m_note.get("beat", 0.0))
                if mb >= max_render_beat:
                    continue
                mdur = float(m_note.get("duration", 0.5))
                vel_g = (float(m_note.get("velocity", 90)) / 110.0) * energy_gain
                start_i = int(round(mb * sec_per_beat * sr))
                n_samp = min(render_samples - start_i, max(24, int(round(mdur * sec_per_beat * sr))))
                if n_samp <= 0:
                    continue
                ml, mr = _synth_arp_or_lead_note(
                    midi_to_hz(int(m_note.get("pitch", 65))),
                    n_samp,
                    sr,
                    vocal_spec.instrument,
                    is_lead=True,
                )
                raw_stems["vocal"][start_i : start_i + len(ml), 0] += ml * vel_g * 0.45
                raw_stems["vocal"][start_i : start_i + len(mr), 1] += mr * vel_g * 0.45

    # Synthesize trilingual guide singing voice onto `vocal` stem where lyric tokens exist
    if blueprint.vocal_gender != "instrumental":
        voiced_stem = synthesize_vocal_guide_stem(
            blueprint=blueprint,
            total_samples=render_samples,
            sample_rate=sr,
            prefer_edge_tts=prefer_edge_tts,
        )
        raw_stems["vocal"] += voiced_stem

    # Process each stem through its channel strip: 3-band Biquad EQ -> Stereo Reverb -> Kick Sidechain -> Gain & Pan
    spec_map = {
        "vocal": vocal_spec,
        "chords": chords_spec,
        "bass": bass_spec,
        "drums": drums_spec,
        "arp": arp_spec,
    }
    kick_onsets_sorted = sorted(set(kick_onsets_samples))
    processed_full: dict[str, np.ndarray] = {}

    for name, raw_buf in raw_stems.items():
        spec = spec_map[name]
        ch = apply_three_band_eq(
            raw_buf,
            sr=sr,
            low_db=spec.eq_low_db,
            mid_db=spec.eq_mid_db,
            high_db=spec.eq_high_db,
        )
        ch = apply_stereo_reverb(ch, sr=sr, reverb_send=spec.reverb_send)
        if name != "drums" and spec.sidechain_duck > 0.0:
            ch = apply_sidechain_ducking(ch, kick_onsets_sorted, sr=sr, duck_amount=spec.sidechain_duck)
        gl, gr = pan_to_stereo_gains(spec.pan)
        lin_gain = db_to_linear(spec.gain_db)
        ch[:, 0] *= lin_gain * gl
        ch[:, 1] *= lin_gain * gr
        processed_full[name] = ch

    # Sum active tracks according to Solo / Mute matrix
    any_solo = any(spec.solo for spec in spec_map.values())
    ambience = _synthesize_ambience_bed(
        render_samples,
        sr,
        blueprint.ambience_texture,
        loop_lock_samples=loop_samples if is_game_loop else None,
    )

    master_raw = ambience.copy()
    for name, ch_buf in processed_full.items():
        spec = spec_map[name]
        is_audible = spec.solo if any_solo else (not spec.mute)
        if is_audible:
            master_raw += ch_buf

    if is_game_loop:
        folded_probe = _apply_seamless_loop_fold(master_raw, loop_samples, xfade_samples, zero_cross_shift=0)
        zc_shift = find_nearest_upward_zero_crossing(folded_probe, search_window=min(512, loop_samples // 8))
        master_folded = _apply_seamless_loop_fold(master_raw, loop_samples, xfade_samples, zero_cross_shift=zc_shift)
        stems_out = {
            name: np.clip(
                _apply_seamless_loop_fold(buf, loop_samples, xfade_samples, zero_cross_shift=zc_shift),
                -0.98,
                0.98,
            )
            for name, buf in processed_full.items()
        }
        master = normalize_and_limit_master(master_folded, sr=sr, preserve_loop_boundary=True)

        # Synchronized vertical game soundtrack layers (identical sample count & loop phase)
        calm_mix = _apply_seamless_loop_fold(
            processed_full["chords"] + processed_full["arp"] * 0.85 + ambience,
            loop_samples,
            xfade_samples,
            zero_cross_shift=zc_shift,
        )
        tension_mix = _apply_seamless_loop_fold(
            processed_full["chords"] + processed_full["bass"] + processed_full["arp"] + ambience,
            loop_samples,
            xfade_samples,
            zero_cross_shift=zc_shift,
        )
        combat_mix = _apply_seamless_loop_fold(
            processed_full["drums"]
            + processed_full["bass"]
            + processed_full["chords"]
            + processed_full["arp"]
            + processed_full["vocal"] * 0.75,
            loop_samples,
            xfade_samples,
            zero_cross_shift=zc_shift,
        )
        game_layers = {
            "calm": normalize_and_limit_master(calm_mix, sr=sr, target_rms_dbfs=-17.5, preserve_loop_boundary=True),
            "tension": normalize_and_limit_master(tension_mix, sr=sr, target_rms_dbfs=-16.0, preserve_loop_boundary=True),
            "combat": normalize_and_limit_master(combat_mix, sr=sr, target_rms_dbfs=-14.5, preserve_loop_boundary=True),
        }
        boundary_delta = float(np.max(np.abs(master[0] - master[-1])))
    else:
        stems_out = {name: np.clip(buf, -0.98, 0.98) for name, buf in processed_full.items()}
        master = normalize_and_limit_master(master_raw, sr=sr, preserve_loop_boundary=False)
        game_layers = {}
        boundary_delta = float(np.max(np.abs(master[0] - master[-1]))) if len(master) else 0.0

    return {
        "sample_rate": sr,
        "master": master,
        "stems": stems_out,
        "game_layers": game_layers,
        "kick_count": len(kick_onsets_sorted),
        "loop_seamless_boundary_delta": round(boundary_delta, 6),
        "duration_seconds": round(master.shape[0] / sr, 3),
    }


def render_blueprint_to_files(
    blueprint: WishBlueprint,
    output_dir: str | Path,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    prefer_edge_tts: bool = False,
    swing_ratio: float = 0.04,
) -> dict[str, Any]:
    """Renders `master.wav`, `stems/*.wav`, and optional `game_layers/*.wav` to `output_dir` via safe handles."""
    out_root = Path(os.path.abspath(output_dir))
    with ExitStack() as paths:
        output = paths.enter_context(directory_session(out_root, create=True))
        stems = paths.enter_context(output.directory(("stems",), create=True))
        layers = paths.enter_context(output.directory(("game_layers",), create=True)) if blueprint.game_loop_mode else None
        rendered = render_blueprint_stems_and_master(
            blueprint=blueprint, sample_rate=sample_rate, prefer_edge_tts=prefer_edge_tts, swing_ratio=swing_ratio,
        )
        sr = rendered["sample_rate"]

        def write_wav(directory, name, samples):
            data = samples.astype(np.float32)
            write_session_file(directory, name, lambda stream: sf.write(stream, data, sr, format="WAV", subtype="PCM_16"))

        write_wav(output, "master.wav", rendered["master"])
        stem_paths = {}
        for name, samples in rendered["stems"].items():
            write_wav(stems, f"{name}.wav", samples)
            stem_paths[name] = str(out_root / "stems" / f"{name}.wav")

        game_layer_paths = {}
        if layers is not None:
            for name, samples in rendered["game_layers"].items():
                write_wav(layers, f"{name}.wav", samples)
                game_layer_paths[name] = str(out_root / "game_layers" / f"{name}.wav")

    return {
        "engine": "symbolic_whitebox",
        "sample_rate": sr,
        "duration_seconds": rendered["duration_seconds"],
        "master_wav": str(out_root / "master.wav"),
        "stem_wavs": stem_paths,
        "game_layer_wavs": game_layer_paths,
        "loop_seamless_boundary_delta": rendered["loop_seamless_boundary_delta"],
    }
