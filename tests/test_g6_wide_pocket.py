"""Synthetic spectrum and exact legacy boundary for the dormant wide pocket DSP."""
import unittest
from unittest.mock import patch

import numpy as np
from scipy import signal

from studio_core.audio import mix_math, studio_fx
from studio_core.models import TrackMixSpec


FREQUENCIES = (400, 1100, 1800, 3300, 6500)


def sample_bits(x):
    return np.ascontiguousarray(x).view(np.uint64)


def decibels(before, after, rate, frequency, start, channel):
    # Projection onto a known physical frequency, independent of SOS design.
    count = rate // 4
    frames = np.arange(start, start+count, dtype=np.float64)
    wave = np.exp((-2j*np.pi*frequency/rate)*frames)
    reference = abs(before[start:start+count, channel] @ wave)
    observed = abs(after[start:start+count, channel] @ wave)
    return 20*np.log10(observed/reference)


class WideVocalPocketTests(unittest.TestCase):
    def test_targeted_edges_center_and_controls_in_two_channels(self):
        for sr in (16000, 44100, 48000):
            with self.subTest(sample_rate=sr), patch.object(mix_math, "_library", return_value=None):
                t = np.arange(2*sr, dtype=np.float64)/sr
                tones = t[:, None]*(2*np.pi*np.asarray(FREQUENCIES))
                x = np.column_stack((.045*np.sin(tones).sum(axis=1), .04*np.cos(tones+.3).sum(axis=1)))
                env = np.interp(t, [0., .25, .45, 1.1, 1.4, 2.], [0., 0., .1, .1, 0., 0.])
                before, detector = sample_bits(x).copy(), sample_bits(env).copy()
                wide = studio_fx.wide_pocket_eq(x, sr, env, 1.)
                legacy = studio_fx.pocket_eq(x, sr, env, 1.)
                self.assertEqual(wide.shape, x.shape)
                self.assertFalse(np.shares_memory(wide, x))
                np.testing.assert_array_equal(sample_bits(x), before)
                np.testing.assert_array_equal(sample_bits(env), detector)
                np.testing.assert_array_equal(sample_bits(wide[env == 0]), sample_bits(x[env == 0]))
                start = 3*sr//5
                for channel in (0, 1):
                    gains = {f: decibels(x, wide, sr, f, start, channel) for f in FREQUENCIES}
                    self.assertLessEqual(gains[1800], -3.0)
                    self.assertGreaterEqual(gains[1800], -3.55)
                    for edge in (1100, 3300):
                        self.assertLessEqual(gains[edge], -1.45)
                        self.assertLessEqual(gains[edge],
                            decibels(x, legacy, sr, edge, start, channel)-.25)
                    for non_target in (400, 6500):
                        self.assertLess(abs(gains[non_target]), .45)

    def test_fixed_tiles_carry_full_history_even_through_silence(self):
        sr, tile = 16000, studio_fx._WIDE_POCKET_TILE
        rng = np.random.default_rng(42)
        x = np.asfortranarray(rng.normal(0., .08, (2*tile+37, 2)))
        env = np.full(len(x), .08)
        env[2*tile-9:2*tile+5] = 0.
        x[2*tile-4:2*tile+2, 0] = -0.
        amount = .52
        got = studio_fx.wide_pocket_eq(x, sr, env, amount)
        band = signal.sosfilt(signal.butter(1, [1000, 3500], btype="bandpass", fs=sr, output="sos"), x, axis=0)
        depth = np.clip(env, 0., 1/18.)
        depth *= 18*(1 - 10**(-(1.5 + 2*amount)/20))
        expected = x.copy(order="K")
        np.subtract(x, band*depth[:, None], out=expected, where=depth[:, None] != 0)
        np.testing.assert_array_equal(sample_bits(got), sample_bits(expected))

    def test_legacy_body_and_default_chord_call_remain_byte_exact(self):
        sr = 16000
        t = np.arange(16013, dtype=np.float64)/sr
        x = np.column_stack((.1*np.sin(2*np.pi*1410*t), -.07*np.cos(2*np.pi*2970*t)))
        env = np.interp(t, [0., .07, .45, 1.], [0., .15, .012, 0.])
        amount = .67
        coefficients = signal.butter(1, [1200, 3200], btype="bandpass", fs=sr, output="sos")
        depth = (1-10**(-(1.5+2*amount)/20))*np.clip(env*18, 0, 1)
        expected = x-signal.sosfilt(coefficients, x, axis=0)*depth[:, None]
        chord = TrackMixSpec(name="chords", label="Chords", role="chords", instrument="rhodes_ep",
                             comp_amount=0., reverb_send=0., sidechain_duck=0., vocal_pocket_duck=amount)
        with (patch.object(mix_math, "_library", return_value=None),
              patch.object(studio_fx, "wide_pocket_eq", side_effect=AssertionError("opt-in not requested"))):
            np.testing.assert_array_equal(sample_bits(studio_fx.pocket_eq(x, sr, env, amount)),
                                          sample_bits(expected))
            np.testing.assert_array_equal(sample_bits(studio_fx.process_strip(x, sr, chord, [], env)),
                                          sample_bits(expected))

    def test_verified_noops_and_rejects_unbounded_or_malformed_input(self):
        x = np.array([[.2, -.4], [-0., 0.], [.01, .02]], dtype=np.float64)
        e = np.zeros(len(x))
        self.assertIs(studio_fx.wide_pocket_eq(x, 16000, None, 1.), x)
        self.assertIs(studio_fx.wide_pocket_eq(x, 16000, e, 0.), x)
        np.testing.assert_array_equal(sample_bits(studio_fx.wide_pocket_eq(x, 16000, e, .5)), sample_bits(x))
        empty = x[:0]
        self.assertIs(studio_fx.wide_pocket_eq(empty, 16000, e[:0], .5), empty)
        invalid = ((x[:, 0], 16000, e, .5), (x.astype(np.float32), 16000, e, .5),
                   (x, 7999, e, .5), (x, 16000, e[:-1], .5), (x, 16000, e, 1.01),
                   (x, 16000, np.array([0., np.nan, 0.]), .5),
                   (x, 16000, np.array([0., -.01, 0.]), .5),
                   (x*1e10, 16000, e, .5))
        for src, sr, detector, amount in invalid:
            with self.assertRaises(ValueError):
                studio_fx.wide_pocket_eq(src, sr, detector, amount)
        with patch.object(studio_fx, "_WIDE_POCKET_MAX_BYTES", x.nbytes-1):
            with self.assertRaisesRegex(ValueError, "buffer"):
                studio_fx.wide_pocket_eq(x, 16000, e, .5)


if __name__ == "__main__":
    unittest.main()
