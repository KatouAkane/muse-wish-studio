"""NumPy implementation of the BS.1770 stereo programme meter and true-peak guard."""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

# ITU-R BS.1770-5 Annex 1, Tables 1 and 2 define these at 48 kHz:
# https://www.itu.int/rec/R-REC-BS.1770-5-202311-I/en
_SHELF = ((1.53512485958697, -2.69169618940638, 1.19839281085285),
          (1., -1.69065929318241, .73248077421585))
_RLB = ((1., -2., 1.), (1., -1.99004745483398, .99007225036621))
_TARGET = -14.
_CEILING = 10 ** (-1.15 / 20)


@lru_cache(maxsize=8)
def _weighting_response(rate: int) -> tuple[int, np.ndarray]:
    # Translate the 48 kHz filters to the input clock via inverse/reapplied
    # bilinear transform, preserving their analogue frequency response.
    nfft = 1 << math.ceil(math.log2(max(4096, .33 * rate)))
    z = np.exp(-2j * np.pi * np.arange(nfft // 2 + 1) / nfft)
    ratio = rate / 48000
    z_ref = ((1 - ratio) + (1 + ratio) * z) / ((1 + ratio) + (1 - ratio) * z)

    def response(coefs):
        b, a = coefs
        return ((b[0] + z_ref * (b[1] + z_ref * b[2]))
                / (a[0] + z_ref * (a[1] + z_ref * a[2])))

    # Truncate only after 130 ms (well below PCM16 resolution for these poles).
    tail = round(rate * .130)
    impulse = np.fft.irfft(response(_SHELF) * response(_RLB), n=nfft)
    impulse[tail:] = 0
    return tail - 1, np.fft.rfft(impulse)[:, None]


def _weighted_block_energy(x: np.ndarray, rate: int) -> np.ndarray:
    overlap, response = _weighting_response(rate)
    nfft = (len(response) - 1) * 2
    step = nfft - overlap
    result = np.empty(len(x), dtype=np.float64)
    padded = np.pad(x, ((overlap, 0), (0, 0)))
    for i in range(0, len(x), step):
        segment = padded[i:i+nfft]
        block = np.fft.irfft(np.fft.rfft(segment, nfft, axis=0) * response, nfft, axis=0)
        alive = block[overlap:overlap + min(step, len(x) - i)]
        result[i:i + len(alive)] = np.einsum("ij,ij->i", alive, alive)
    return result


def integrated_lufs(x: np.ndarray, rate: int) -> float:
    """K-weighted linked stereo energy, 400 ms blocks, −70 absolute/−10 relative gates."""
    hop, block = round(.1 * rate), round(.4 * rate)
    if len(x) < block:
        raise ValueError("Programme is shorter than the loudness integration block")
    prefix = np.r_[0., np.cumsum(_weighted_block_energy(x, rate))]
    starts = np.arange(0, len(x) - block + 1, hop)
    powers = (prefix[starts + block] - prefix[starts]) / block
    powers = powers[powers > 10 ** ((-70 + .691) / 10)]
    if not len(powers):
        return -math.inf
    gated = powers[powers > float(powers.mean()) * .1]
    if not len(gated):
        return -math.inf
    return -.691 + 10 * math.log10(float(gated.mean()))


@lru_cache(maxsize=1)
def _interp_fir() -> tuple[np.ndarray, ...]:
    # Non-integer phases on a 4x grid; longer-than-Annex support and
    # explicit normalization give a conservative low-error passband.
    grid = np.arange(-32, 33, dtype=np.float64)
    result = []
    for phase in (.25, .50, .75):
        kernel = np.sinc(grid - phase) * np.kaiser(len(grid), 9.)
        result.append((kernel / kernel.sum())[::-1].copy())
    return tuple(result)


def true_peak(x: np.ndarray) -> float:
    """4x sinc-interpolated absolute peak, including sample anchors and filter edge tails."""
    peak = float(np.max(np.abs(x)))
    if peak == 0.:
        return peak
    for channel in x.T:
        for fir in _interp_fir():
            padded = np.pad(channel, 32)
            peak = max(peak, float(np.max(np.abs(np.convolve(padded, fir, mode="full")))))
    return peak


def pcm16(x: np.ndarray) -> np.ndarray:
    return np.clip(np.rint(x * 32768), -32768, 32767).astype("<i2")


def _soft_linked_peak_control(x: np.ndarray, rate: int) -> np.ndarray:
    # A 10 ms linked gain control shaped across ~70 ms lookahead/release.
    # Per-block peak requirements are extended before the smoother so a
    # narrow click cannot escape at the exact boundary between blocks.
    hop = max(1, rate // 100)
    n = math.ceil(len(x) / hop)
    padded = np.pad(x, ((0, n * hop - len(x)), (0, 0)))
    peak = np.max(np.abs(padded).reshape(n, hop, 2), axis=(1, 2))
    required = np.minimum(1., .85 / np.maximum(peak, 1e-8))
    ext = np.pad(required, (8, 8), mode="edge")
    extended = np.min(np.lib.stride_tricks.sliding_window_view(ext, 17), axis=1)
    kernel = np.hanning(15)
    control = np.convolve(np.pad(extended, (7, 7), mode="edge"), kernel / kernel.sum(), mode="valid")
    gain = np.interp(np.arange(len(x)), np.arange(n) * hop + (hop - 1) / 2, control)
    return x * gain[:, None]


def master_dialogue(x: np.ndarray, rate: int) -> tuple[np.ndarray, float, float]:
    """Calibrate, PCM-encode, and reject unless both published PCM gates pass."""
    for _ in range(4):
        level = integrated_lufs(x, rate)
        if not math.isfinite(level):
            raise ValueError("Cannot calibrate silent programme to −14 LUFS")
        x = x * 10 ** ((_TARGET - level) / 20)
        if true_peak(x) > _CEILING:
            x = _soft_linked_peak_control(x, rate)
            level = integrated_lufs(x, rate)
            peak = true_peak(x)
            gain = min(10 ** ((_TARGET - level) / 20), _CEILING / max(peak, 1e-12))
            x = x * gain
        encoded = pcm16(x)
        reconstructed = encoded.astype(np.float32) / 32768.
        lufs = integrated_lufs(reconstructed, rate)
        dbtp = 20 * math.log10(max(true_peak(reconstructed), 1e-12))
        if -15. <= lufs <= -13. and dbtp <= -1.:
            return encoded, lufs, dbtp
    raise ValueError("Dialogue programme cannot satisfy both the −14 LUFS and −1 dBTP gates")
