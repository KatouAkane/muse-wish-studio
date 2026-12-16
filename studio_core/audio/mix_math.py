"""Deterministic stereo math. NumPy/SciPy work without a compiler or native build."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import ctypes as ct
from functools import lru_cache
import hashlib
import os
from pathlib import Path

import numpy as np
from scipy import signal


# Only leaf kernels run here. Reuse a bounded set of threads across the
# mix and both FIR passes, including across consecutive fader requests.
_vectors = ThreadPoolExecutor(max_workers=6, thread_name_prefix="mix-vector")

# Bound portable scratch to cache-sized tiles, independent of song length.
_PCM_TILE_FRAMES = 65536
_BUS_TILE_FRAMES = 16384


@lru_cache(maxsize=1)
def _library():
    if os.name != "nt" or ct.sizeof(ct.c_void_p) != 8 or os.environ.get("MUSEWISH_PORTABLE_DSP") == "1":
        return None
    try:
        if not ct.windll.kernel32.IsProcessorFeaturePresent(40):  # PF_AVX2_INSTRUCTIONS_AVAILABLE
            return None
        src = Path(__file__).with_name("mix_kernels.c")
        digest = hashlib.sha256(src.read_bytes()).hexdigest()[:16]
        lib = ct.CDLL(str(src.with_name(f"_mix_avx2_{digest}.dll").resolve()))
        ptr, n = ct.c_void_p, ct.c_int
        lib.mix_width.argtypes = [ptr,n,ct.c_double,ct.c_double,ptr,n]
        lib.mix_width.restype = None
        lib.mix_glue.argtypes = [ptr,n,ptr,n]
        lib.mix_glue.restype = None
        lib.mix_fader.argtypes = [ptr,ptr,ptr,ptr,n]
        lib.mix_fader.restype = None
        lib.mix_bus.argtypes = [ptr, ptr, n, ptr, n]
        lib.mix_bus.restype = None
        lib.mix_sos.argtypes = [ptr, ptr, n, ptr, n]
        lib.mix_sos.restype = None
        lib.mix_peak.argtypes = [ptr, n, ptr]
        lib.mix_peak.restype = ct.c_double
        lib.mix_pcm.argtypes = [ptr, ptr, n, ptr]
        lib.mix_pcm.restype = n
        lib.mix_levels.argtypes = [ptr, n, ptr]
        lib.mix_levels.restype = n
        lib.mix_drive.argtypes = [ptr, n, ct.c_double, ptr]
        lib.mix_drive.restype = n
        lib.mix_energy.argtypes = [ptr, ptr, n, ptr]
        lib.mix_energy.restype = None
        lib.mix_pcm_stats.argtypes = [ptr, n, ptr]
        lib.mix_pcm_stats.restype = n
        return lib
    except (AttributeError, OSError):
        return None


def _real_stereo(a):
    return a.ndim == 2 and a.shape[1] == 2 and a.dtype == np.float64


def _stereo(a):
    return _real_stereo(a) and a.flags.c_contiguous and a.size < 2**30


def pcm16(samples, stem_gain=None):
    gains = None if stem_gain is None else (ct.c_double * 2)(*stem_gain)
    lib = _library()
    if lib and _stereo(samples):
        pcm = np.empty(samples.shape, dtype="<i2")
        if not lib.mix_pcm(samples.ctypes.data, pcm.ctypes.data, samples.size, gains):
            raise ValueError("Non-finite output samples")
        return pcm
    if _real_stereo(samples) and len(samples) > _PCM_TILE_FRAMES:
        frames = _PCM_TILE_FRAMES
        pcm = np.empty(samples.shape, dtype="<i2")
        floating = np.empty((frames, 2), dtype=np.float32)
        scaled = np.empty((frames, 2), dtype=np.float64) if stem_gain is not None else None
        for start in range(0, len(samples), frames):
            part = samples[start:start + frames]
            block = floating[:len(part)]
            if scaled is not None:
                wet = scaled[:len(part)]
                np.multiply(part, stem_gain, out=wet)
                np.clip(wet, -.98, .98, out=wet)
                part = wet
            np.copyto(block, part, casting="unsafe")
            _pcm16_round_in_place(block)
            pcm[start:start + frames] = block
        return pcm
    if stem_gain is not None:
        samples = np.multiply(samples, stem_gain)
        np.clip(samples, -.98, .98, out=samples)
    data = samples.astype(np.float32)
    _pcm16_round_in_place(data)
    return data.astype("<i2", order="C")


def _pcm16_round_in_place(data):
    # Float32 conversion before flooring is part of the WAV byte contract.
    if not np.isfinite(data).all():
        raise ValueError("Non-finite output samples")
    data *= 32768
    np.floor(data, out=data)
    np.clip(data, -32768, 32767, out=data)


def levels(x):
    """Finite check, sample peak, count above the clipping threshold and per-channel DC."""
    lib = _library()
    if not x.size:
        return None
    if lib and _stereo(x):
        values = np.empty(4)
        count = lib.mix_levels(x.ctypes.data, len(x), values.ctypes.data)
        if count < 0:
            return None
        return float(max(values[2:])), count, float(max(abs(values[:2])) / len(x))
    if not np.all(np.isfinite(x)):
        return None
    magnitude = np.abs(x)
    return (float(magnitude.max()), int(np.count_nonzero(magnitude >= .999)),
            float(np.max(np.abs(np.mean(x, axis=0)))))


def drive(x, gain):
    lib = _library()
    if lib and _stereo(x) and x.flags.writeable:
        indices = np.empty(x.size, dtype=np.int32)
        count = lib.mix_drive(x.ctypes.data, x.size, gain, indices.ctypes.data)
        return x.reshape(-1), indices[:count]
    x *= gain
    return x, np.abs(x) > .65


def stereo_energy(sos, x):
    lib = _library()
    coeff = np.ascontiguousarray(sos, dtype=np.float64)
    if lib and _stereo(x) and coeff.shape == (2, 6) and np.all(coeff[:, 3] == 1):
        out = np.empty(len(x))
        lib.mix_energy(x.ctypes.data, out.ctypes.data, len(x), coeff.ctypes.data)
        return out
    y = stereo_filter(sos, x)
    return np.einsum("ij,ij->i", y, y)


def power_peak(x):
    lib = _library()
    if lib and _stereo(x) and x.size:
        stats = np.empty(2)
        if lib.mix_pcm_stats(x.ctypes.data, x.size, stats.ctypes.data):
            return float(stats[0]), float(stats[1])
    return float(np.mean(x * x)), float(np.max(np.abs(x)))


def stereo_filter(sos, x):
    lib = _library()
    if not lib or not _stereo(x):
        return signal.sosfilt(sos, x, axis=0)
    coeff = np.ascontiguousarray(sos, dtype=np.float64)
    if coeff.ndim != 2 or coeff.shape[1] != 6 or not len(coeff) or not np.all(coeff[:, 3] == 1):
        return signal.sosfilt(sos, x, axis=0)
    out = np.empty_like(x)
    lib.mix_sos(x.ctypes.data, out.ctypes.data, len(x), coeff.ctypes.data, len(coeff))
    return out


def automate_fader(x, rate, bp, name, copy=True):
    lanes = bp.automation_lanes.get(name, {})
    volume, pan = lanes.get("volume"), lanes.get("pan")
    if not volume and not pan:
        return x
    def positions(points):
        return [p["beat"]*60*rate/bp.bpm for p in points or ()]
    def values(points):
        return [p["value"] for p in points]
    # Include both sides of fractional-frame knots, even on very short ramps.
    knots = np.asarray(positions(volume)+positions(pan))
    steps = np.arange(0,len(x),32) if pan else []
    at = np.unique(np.clip(np.r_[0, steps, np.floor(knots), np.ceil(knots), len(x)],
                           0,len(x)).astype(np.int32))
    gains = np.ones((len(at),2))
    if pan:
        angle = (1+np.interp(at,positions(pan),values(pan)))*(np.pi/4)
        gains[:,0],gains[:,1] = np.cos(angle),np.sin(angle)
        if name=="master":
            gains *= 2**.5
    if volume:
        gains *= np.interp(at,positions(volume),values(volume))[:,None]
    y = np.empty_like(x) if copy else x
    lib = _library()
    if lib and _stereo(x) and _stereo(y) and y.flags.writeable:
        # Independent groups of knots share one endpoint but no output frames.
        # Keep absolute frame numbers to preserve fractional ramp rounding.
        def ramp(start):
            count = min(8193, len(at)-start)
            lib.mix_fader(x.ctypes.data, y.ctypes.data, at.ctypes.data+4*start,
                          gains.ctypes.data+16*start, count)
        if len(at) <= 8193:
            ramp(0)
        else:
            list(_vectors.map(ramp, range(0,len(at)-1,8192)))
    else:
        shared_volume = not pan and _real_stereo(x)
        # Cast ramp coordinates and pack gain lanes once. Each interpolation
        # receives the exact original neighbouring knots, not a resampled grid.
        ramp_frames = at.astype(np.float64)
        curves = np.ascontiguousarray(gains.T)
        for start in range(0, len(x), 65536):
            stop = min(start + 65536, len(x))
            frames = np.arange(start, stop, dtype=np.float64)
            a = max(0, int(np.searchsorted(ramp_frames, start, side="right")) - 1)
            b = int(np.searchsorted(ramp_frames, stop - 1, side="left")) + 1
            knots = ramp_frames[a:b]
            if shared_volume:
                # VOL-only uses identical knots on both sides. Calculate
                # that exact interpolation once and broadcast it to L/R.
                volume_gain = np.interp(frames, knots, curves[0, a:b])
                np.multiply(x[start:stop], volume_gain[:, None], out=y[start:stop])
            else:
                for side in range(2):
                    y[start:stop, side] = x[start:stop, side] * np.interp(frames, knots, curves[side, a:b])
    return y


def sum_channels(bed, channels):
    """Accumulate unclipped pre-fader data in track order with per-side gains."""
    lib = _library()
    if not lib or not _stereo(bed) or any(not _stereo(x) or x.shape != bed.shape for x, _, _ in channels):
        portable_stereo = (isinstance(channels, (list, tuple)) and _real_stereo(bed) and all(
            _real_stereo(x) and x.shape == bed.shape for x, _, _ in channels
        ))
        if not portable_stereo or len(bed) <= _BUS_TILE_FRAMES or not channels:
            out = bed.copy()
            tmp = np.empty_like(out)
            for x, l, r in channels:
                np.multiply(x, (l, r), out=tmp)
                out += tmp
            return out
        # Reuse one small scratch tile alongside its output slice. Keep an
        # explicit multiply and the original per-frame track addition order.
        out = np.empty_like(bed)
        scratch = np.empty((_BUS_TILE_FRAMES, 2), dtype=bed.dtype)
        gains = [np.array((l, r), dtype=bed.dtype) for _, l, r in channels]
        for start in range(0, len(bed), _BUS_TILE_FRAMES):
            stop = start + _BUS_TILE_FRAMES
            dest = out[start:stop]
            temp = scratch[:len(dest)]
            np.copyto(dest, bed[start:stop])
            for (source, _, _), gain in zip(channels, gains):
                np.multiply(source[start:stop], gain, out=temp)
                np.add(dest, temp, out=dest)
        return out
    sources = np.array([bed.ctypes.data, *(x.ctypes.data for x, _, _ in channels)], dtype=np.uintp)
    gains = np.array([(l, r) for _, l, r in channels], dtype=np.float64)
    out = np.empty_like(bed)
    def accumulate(start):
        offset = start * 16
        addresses = sources + offset
        lib.mix_bus(addresses.ctypes.data, gains.ctypes.data, len(channels),
                    out.ctypes.data + offset, min(262144, len(out)-start) * 2)

    if len(out) < 262144:
        accumulate(0)
    else:
        list(_vectors.map(accumulate, range(0, len(out), 262144)))
    return out


def vector_peak(x, fir):
    """Reduce all four FIR phases without allocating the 4x expanded signal."""
    lib = _library()
    if not lib or not _stereo(x) or len(fir) != 81 or len(x) < 128:
        return None
    taps = np.zeros((4, 21), dtype=np.float64)
    for phase in range(4):
        part = fir[phase::4]
        taps[phase, -len(part):] = part[::-1]

    # Split the interior only. Edge samples get the exact zero extension.
    def scan(start):
        count = min(131072, len(x) - 20 - start)
        return lib.mix_peak(x.ctypes.data + 16 * start, count, taps.ctypes.data)

    left = np.pad(x[:20], ((10, 0), (0, 0)))
    right = np.pad(x[-20:], ((0, 10), (0, 0)))
    edge = max(lib.mix_peak(a.ctypes.data, 10, taps.ctypes.data) for a in (left, right))
    if len(x) <= 131072:
        return max(edge, scan(0))
    return max(edge, *_vectors.map(scan, range(0, len(x) - 20, 131072)))
