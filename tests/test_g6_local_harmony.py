"""Scored single-note F0 and formant evidence independent of the DSP under test."""
import unittest

import numpy as np
from scipy import linalg, signal

from studio_core.audio.vocal_articulation import _synthesize_scored_harmony_note


RATE = 16000
FRAMES = 24000
SOURCE_F0 = 125.
TARGET_MIDI = 52  # E3, a preselected note from the hypothetical harmony score
TARGET_F0 = 440*2**((TARGET_MIDI-69)/12)
RESONATORS = ((620., 140.), (1550., 190.), (2600., 290.))
VOICE_WINDOW = slice(6400, 12800)  # stationary portion shared with the naïve control


def source_vowel():
    # Known poles and exact glottal period, independent of pitch/envelope estimation.
    pulse = np.zeros(FRAMES)
    pulse[::128] = 1.
    voice = signal.lfilter([1.], [1., -.75], pulse)
    for hz, bandwidth in RESONATORS:
        radius = np.exp(-np.pi*bandwidth/RATE)
        theta = 2*np.pi*hz/RATE
        voice = signal.lfilter([1-radius], [1., -2*radius*np.cos(theta), radius**2], voice)
    edge = np.arange(FRAMES)
    voice *= (.38/np.abs(voice).max())*np.minimum(1., np.minimum(edge, edge[::-1])/(.07*RATE))
    return np.repeat(voice[:, None], 2, axis=1).astype(np.float32)


def f0_fft(samples):
    frame = np.asarray(samples[VOICE_WINDOW], dtype=np.float64)
    peak = np.abs(np.fft.rfft((frame-frame.mean())*np.hanning(len(frame)), n=65536))
    hz = np.fft.rfftfreq(65536, 1/RATE)
    bins = np.flatnonzero((90 <= hz) & (hz <= 225))
    k = int(bins[np.argmax(peak[bins])])
    if peak[k] < .0003 or k in (bins[0], bins[-1]):
        raise ValueError("No independent spectral fundamental")
    a, b, c = np.log(peak[k-1:k+2]+1e-14)
    return (k+.5*(a-c)/(a-2*b+c))*RATE/65536


def formants_lpc(samples):
    # LPC pole spectrum, not the resynthesizer's cepstral envelope or F0 detector.
    order = 14
    frame = np.asarray(samples[VOICE_WINDOW], dtype=np.float64)
    frame = (frame-frame.mean())*np.hamming(len(frame))
    cov = np.array([frame[i:] @ frame[:len(frame)-i] for i in range(order+1)])
    if cov[0] < 1e-8:
        raise ValueError("No independent LPC spectrum")
    cov[0] *= 1.000001
    coeff = linalg.solve_toeplitz(cov[:-1], -cov[1:])
    nfft = 32768
    estimate = 1/np.maximum(np.abs(np.fft.rfft(np.r_[1., coeff], n=nfft)), 1e-10)
    hz = np.fft.rfftfreq(nfft, 1/RATE)
    found = []
    for low, high in ((420, 1050), (1200, 2350)):
        slots = np.flatnonzero((low <= hz) & (hz <= high))
        k = int(slots[np.argmax(estimate[slots])])
        if k in (slots[0], slots[-1]):
            raise ValueError("The LPC formant peak was not inside its fixed band")
        found.append(hz[k])
    return np.asarray(found)


def cents(value, target):
    return abs(1200*np.log2(value/target))


class ScoredHarmonyNoteTests(unittest.TestCase):
    def test_independent_pitch_and_formants_reject_naive_same_pitch_resampling(self):
        take = source_vowel()
        before = take.tobytes()
        voiced = _synthesize_scored_harmony_note(take, RATE, TARGET_MIDI)
        self.assertEqual(voiced.shape, take.shape)
        self.assertFalse(np.shares_memory(voiced, take))
        self.assertEqual(take.tobytes(), before)
        self.assertTrue(np.isfinite(voiced).all())
        self.assertLessEqual(np.abs(voiced).max(), .95+1e-15)
        np.testing.assert_array_equal(voiced[[0, -1]], 0.)
        self.assertLess(cents(f0_fft(take[:, 0]), SOURCE_F0), 15.)
        self.assertLess(cents(f0_fft(voiced[:, 0]), TARGET_F0), 15.)

        nominal = np.array([v[0] for v in RESONATORS[:2]])
        reference = formants_lpc(take[:, 0])
        measured = formants_lpc(voiced[:, 0])
        self.assertTrue(np.all(np.abs(reference-nominal)/nominal <= .08), reference)
        self.assertTrue(np.all(np.abs(measured-reference)/reference <= .10), (reference, measured))

        # Same target pitch by a duration-altering resample, padded to the
        # same output length. Analysis stays in the common voiced interval.
        points = np.arange(len(take), dtype=np.float64)
        naive = np.interp(points*(TARGET_F0/SOURCE_F0), points, take[:, 0], right=0.)
        self.assertEqual(len(naive), len(voiced))
        self.assertLess(cents(f0_fft(naive), TARGET_F0), 15.)
        wrong = formants_lpc(naive)
        self.assertTrue(np.all(np.abs(wrong-reference)/reference >= .20), (reference, wrong))

    def test_silence_and_out_of_scope_notes_are_not_emitted_as_harmony(self):
        take = source_vowel()
        silence = np.zeros_like(take)
        for oracle in (f0_fft, formants_lpc):
            with self.assertRaises(ValueError):
                oracle(silence[:, 0])
        with self.assertRaisesRegex(ValueError, "audibly voiced"):
            _synthesize_scored_harmony_note(silence, RATE, TARGET_MIDI)
        inverted = np.column_stack((take[:, 0], -take[:, 0]))
        with self.assertRaisesRegex(ValueError, "audibly voiced"):
            _synthesize_scored_harmony_note(inverted, RATE, TARGET_MIDI)
        with self.assertRaisesRegex(ValueError, "two to seven"):
            _synthesize_scored_harmony_note(take, RATE, 47)
        with self.assertRaisesRegex(ValueError, "two to seven"):
            _synthesize_scored_harmony_note(take, RATE, 64)
        for samples, sr, target in ((take[:, 0], RATE, TARGET_MIDI), (take[:2400], RATE, TARGET_MIDI),
                                    (np.resize(take, (2*RATE+1, 2)), RATE, TARGET_MIDI),
                                    (take, 8000, TARGET_MIDI), (take, RATE, True),
                                    (take, RATE, 77), (take*4, RATE, TARGET_MIDI)):
            with self.assertRaises(ValueError):
                _synthesize_scored_harmony_note(samples, sr, target)


if __name__ == "__main__":
    unittest.main()
