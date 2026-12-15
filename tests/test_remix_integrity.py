"""Numerical and on-disk oracles for the optional accelerated remix path."""
import hashlib
import io
import unittest
from unittest.mock import patch

import numpy as np
from scipy import signal
import soundfile as sf

from studio_core.audio import mix_math
from studio_core.audio.offline_synth import (
    canonical_pcm16_info, encode_stereo_wav, normalize_and_limit_master,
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

