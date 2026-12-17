"""Frozen measurement math, gates and phrase boundaries for the v5.0 observation."""
import unittest

from scripts import benchmark_edit_v50 as judge


class EditV50ObservationTests(unittest.TestCase):
    def test_24_unsorted_samples_median_p95_and_strict_target(self):
        ns = [x*1_000_000 for x in range(192, 168, -1)]
        r = judge.summarize(ns, True)
        self.assertEqual(r["elapsed_ns"], ns)
        self.assertEqual(r["median_ns_x2"], 361_000_000)
        self.assertEqual(r["median_ms"], 180.5)
        self.assertEqual(r["p95_ns"], 191_000_000)
        self.assertEqual(r["strictly_under_target"], 11)
        self.assertFalse(r["median_under_target"])
        self.assertNotIn("target_ms", judge.summarize(ns, False))
        for invalid in (ns[:23], [True]*24, [0]*24, [1.0]*24):
            with self.assertRaises(judge.EvidenceError):
                judge.summarize(invalid, True)

    def test_phrase_bounds_use_exact_authored_line_and_section(self):
        words = [dict(section="x", line=0, start_ms=100, end_ms=250),
                 dict(section="x", line=0, start_ms=530, end_ms=740),
                 dict(section="x", line=1, start_ms=800, end_ms=900),
                 dict(section="y", line=0, start_ms=920, end_ms=1100)]
        self.assertEqual(judge.phrase_window(words, "x", {"id": 1}, 0, 44100), (4410, 32634))
        self.assertEqual(judge.phrase_window(words, "x", {"id": 0}, 5000, 32000), (5000, 32000))
        for anchor in (True, -1, 3, 4):
            with self.assertRaises(judge.EvidenceError):
                judge.phrase_window(words, "x", {"id": anchor}, 0, 44100)
        with self.assertRaises(judge.EvidenceError):
            judge.phrase_window(words, "x", {"id": 1}, 36000, 44100)

    def test_g5_first_jump_preserves_gate_chunk_and_channel_selection(self):
        import numpy as np
        values = np.zeros((131160, 2), dtype=np.float64)
        right_step = 131072 + 7
        values[right_step:,1] = .75
        point = judge.jump_evidence(values, np)
        self.assertEqual((point["frame"],point["channel"],point["chunk_offset"],point["branch"]),
                         (right_step-1,1,6,"local_ratio"))
        self.assertGreater(point["ratio"],8)
        self.assertLess(point["local_count"],33)
        local = judge.motion_window(values,point["frame"],point["channel"],np)
        self.assertEqual(local["jump_at_frame"],.75)
        self.assertEqual(local["peak"],.75)
        crowded = np.zeros((300,2),dtype=np.float64)
        crowded[::2,0] = .8
        self.assertIsNone(judge.jump_evidence(crowded,np))
        crowded[1::2,0] = -.8
        self.assertEqual(judge.jump_evidence(crowded,np)["branch"],"absolute")

    def test_failed_gate_is_observed_not_reclassified_and_no_unbounded_fields(self):
        g5 = "G5_acoustic_clarity"
        raw = {"gates": {g5: dict(passed=False, pitch_error_cents=18.1, clarity_db=-25.3,
                                  peak_delta=.25, high_frequency_ratio=.11, summary="not for logs")}}
        self.assertEqual(judge.gate_values(raw, {g5}), {g5: False})
        self.assertEqual(judge.g5_values(raw), dict(passed=False, pitch_error_cents=18.1, clarity_db=-25.3,
                                                   peak_delta=.25, high_frequency_ratio=.11))
        with self.assertRaises(judge.EvidenceError):
            judge.gate_values(raw, {g5, "G1_true_peak"})
        raw["gates"][g5]["clarity_db"] = float("nan")
        with self.assertRaises(judge.EvidenceError):
            judge.g5_values(raw)
