"""Numerical and on-disk oracles for the optional accelerated remix path."""
import hashlib
import io
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from scipy import signal
import soundfile as sf

from studio_core.audio import mix_math, studio_fx
from studio_core.audio.offline_synth import (
    _PEAK_FIR, canonical_pcm16_info, encode_stereo_wav, normalize_and_limit_master,
    rbj_high_shelf_sos, rbj_highpass_sos, true_peak_4x,
)
from studio_core.audio_qa_gate import evaluate_g1_true_peak, evaluate_g2_loudness_dynamics
from studio_core.safe_fs import sha256_bytes
from tests.parallel_suite import load_tests


class RemixMath(unittest.TestCase):
    def test_hash_binary_boundary_and_embedded_nul(self):
        data = bytes(range(256)) * 8193
        for length in (0, 65535, 65536, 65537, len(data) - 1):
            self.assertEqual(sha256_bytes(data[:length]), hashlib.sha256(data[:length]).hexdigest())

    def test_bus_and_filter_preserve_order_and_quiet_tails(self):
        rng = np.random.default_rng(308)
        bed = rng.normal(size=(262169, 2))
        bed[:12] = 0.
        x = rng.normal(size=bed.shape)
        x[:24] = 1e-310
        channels = [(x, .625, .78), (bed, -.123, 1.125), (x, .003, .07)]
        expected = bed.copy()
        for channel, left, right in channels:
            expected += channel * (left, right)
        bus = mix_math.sum_channels(bed, channels)
        np.testing.assert_array_equal(bus, expected)
        sos = np.vstack([rbj_high_shelf_sos(1681.97, 3.9998, 44100, slope=1.),
                         rbj_highpass_sos(38.135, .5003, 44100)])
        filtered = signal.sosfilt(sos, bus, axis=0)
        np.testing.assert_array_equal(mix_math.stereo_filter(sos, bus), filtered)
        np.testing.assert_array_equal(mix_math.stereo_energy(sos, bus),
                                      np.einsum("ij,ij->i", filtered, filtered))

    def test_portable_true_peak_keeps_phase_and_overlap_at_all_edges(self):
        rng = np.random.default_rng(313)
        stereo = rng.normal(0., .04, (131101, 2))
        for frame, channel in ((0, 1), (131071, 0), (131072, 1), (len(stereo)-1, 0)):
            with self.subTest(frame=frame, channel=channel):
                probe = stereo.copy()
                probe[frame, channel] = -1.2
                if frame + 1 < len(probe):
                    probe[frame + 1, channel] = -1.1
                # Original interleaved SciPy path, processed as one block.
                phases = signal.upfirdn(_PEAK_FIR, probe, up=4, axis=0)[40:40 + 4 * len(probe)]
                expected = max(float(phases.max()), -float(phases.min()))
                with patch.object(mix_math, "_library", return_value=None):
                    self.assertEqual(true_peak_4x(probe), expected)
                    mono_phases = phases[:, channel]
                    mono_expected = max(float(mono_phases.max()), -float(mono_phases.min()))
                    self.assertEqual(true_peak_4x(probe[:, channel]), mono_expected)

    def test_portable_linked_gain_matches_full_frame_interpolation(self):
        rng = np.random.default_rng(314)
        stereo = rng.normal(size=(131097, 2))
        step = 220
        gain = rng.uniform(.19, 1.2, size=(len(stereo)+step-1)//step)
        knots = np.arange(len(gain)+1) * step
        expected = stereo * np.interp(np.arange(len(stereo)), knots, np.pad(gain, (0,1), mode="edge"))[:,None]
        with patch.object(studio_fx, "_library", return_value=None):
            studio_fx._apply_gain(stereo, gain, step)
        np.testing.assert_array_equal(stereo, expected)

    def test_portable_fader_keeps_fractional_knots_across_tiles(self):
        rng = np.random.default_rng(316)
        audio = rng.normal(size=(131097, 2))
        sample_rate, bpm = 44100, 131
        capture = lambda points: np.array(points) * 60 * sample_rate / bpm
        vol_beats, volumes = [.013, 3.244, 5.1], [.25, 1.25, .78]
        pan_beats, pans = [0., 1.65, 4.991], [-.65, .81, -.31]
        bp = SimpleNamespace(bpm=bpm, automation_lanes={"chords": dict(
            volume=[dict(beat=b, value=v) for b,v in zip(vol_beats, volumes)],
            pan=[dict(beat=b, value=v) for b,v in zip(pan_beats, pans)],
        )})
        vol_frames, pan_frames = capture(vol_beats), capture(pan_beats)
        knots = np.r_[vol_frames, pan_frames]
        at = np.unique(np.clip(np.r_[0, np.arange(0, len(audio), 32), np.floor(knots),
                                     np.ceil(knots), len(audio)], 0, len(audio)).astype(np.int32))
        angle = (1 + np.interp(at, pan_frames, pans)) * (np.pi / 4)
        gain = np.column_stack([np.cos(angle), np.sin(angle)])
        gain *= np.interp(at, vol_frames, volumes)[:, None]
        expected = audio * np.column_stack([np.interp(np.arange(len(audio)), at, gain[:, side])
                                            for side in range(2)])
        with patch.object(mix_math, "_library", return_value=None):
            actual = mix_math.automate_fader(audio, sample_rate, bp, "chords")
            np.testing.assert_array_equal(actual, expected)
            target = audio.copy()
            mix_math.automate_fader(target, sample_rate, bp, "chords", copy=False)
        np.testing.assert_array_equal(target, expected)

    def test_portable_pcm_tiles_preserve_rounding_rails_and_strides(self):
        rng = np.random.default_rng(315)
        grid = rng.integers(-32770, 32770, size=(65561, 2)) / 32768.
        x = np.asfortranarray(np.nextafter(grid, [-np.inf, np.inf]))
        x[65535:65539] = [[-1., 1.], [1.1, -1.1], [-0., 0.], [-1e-30, 1e-30]]
        original = x.copy(order="F")
        with patch.object(mix_math, "_library", return_value=None):
            for gains in (None, (.77, 1.35)):
                scaled = x if gains is None else np.clip(x * gains, -.98, .98)
                expected = np.clip(np.floor(scaled.astype(np.float32) * 32768), -32768, 32767)
                actual = mix_math.pcm16(x, gains)
                self.assertEqual(actual.dtype, np.dtype("<i2"))
                self.assertTrue(actual.flags.c_contiguous)
                self.assertEqual(actual.tobytes(), expected.astype("<i2", order="C").tobytes())
        np.testing.assert_array_equal(x.view(np.uint64), original.view(np.uint64))

    def test_pcm_matches_libsndfile_and_full_portable_gates(self):
        rng = np.random.default_rng(312)
        x = rng.normal(0, .17, (131099, 2))
        x[:4] = [[1.1, -1.1], [-1., 1.], [-1e-9, 1e-9], [.999, -.999]]
        x[-1] = [-.95, .9]
        expected = io.BytesIO()
        sf.write(expected, x.astype(np.float32), 44100, format="WAV", subtype="PCM_16")
        wav = encode_stereo_wav(x, 44100)
        self.assertEqual(wav, expected.getvalue())
        for gains in ((1.23, .375), (0., 2.), (.981, .981)):
            clipped = np.clip(x * gains, -.98, .98)
            self.assertEqual(encode_stereo_wav(x, 44100, stem_gain=gains), encode_stereo_wav(clipped, 44100))
        self.assertEqual(canonical_pcm16_info(wav[:44]), (44100, len(x) * 4))
        self.assertIsNone(canonical_pcm16_info(wav[:22] + b"\x01" + wav[23:44]))
        signal_pcm = np.frombuffer(wav, dtype="<i2", offset=44).reshape(-1, 2) / 32768.

        def compare():
            return (true_peak_4x(signal_pcm), evaluate_g1_true_peak(signal_pcm, 44100),
                    evaluate_g2_loudness_dynamics(signal_pcm, 44100),
                    encode_stereo_wav(normalize_and_limit_master(x.copy(), 44100), 44100))

        actual = compare()
        with patch.object(mix_math, "_library", return_value=None):
            reference = compare()
        self.assertAlmostEqual(actual[0], reference[0], places=12)
        self.assertFalse(actual[1]["passed"])
        self.assertEqual(actual[1:], reference[1:])
        for value in (np.nan, np.inf, -np.inf):
            x[-1, 0] = value
            self.assertFalse(evaluate_g1_true_peak(x, 44100)["passed"])
            with self.assertRaises(ValueError):
                encode_stereo_wav(x, 44100)
