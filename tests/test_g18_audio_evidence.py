"""Integration witness: synthesize inputs, then demand real G16 C/D output."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import wave

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "produce_g18_audio_evidence.py"


class G18AudioEvidenceTests(unittest.TestCase):
    def _run_producer(self, out: Path, *extra: str):
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--out-dir", str(out), *extra],
            cwd=REPO, capture_output=True, text=True, encoding="utf-8", timeout=145, check=False,
        )

    def test_real_g16_clis_share_the_generated_twelve_second_clock(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp).resolve() / "cut_001_clubroom_sunset_audio"
            run = self._run_producer(out)
            self.assertEqual(run.returncode, 0, (run.stdout, run.stderr))
            marker = out / "audio_evidence.json"
            before = marker.read_bytes()
            evidence = json.loads(before)
            self.assertEqual(evidence, json.loads(run.stdout))
            self.assertEqual(evidence["exit_codes"], {"ingest-audio": 0, "mix-dialogue": 0})
            self.assertEqual((evidence["timing"], evidence["dialogue"], evidence["mix"]),
                             ("C/anime_timing_grid.json", "D/dialogue_mix_manifest.json", "D/mixed_master.wav"))
            self.assertEqual((evidence["fps"], evidence["picture_frames"], evidence["sample_frames"]),
                             (24, 288, 288000))
            self.assertLessEqual(evidence["bpm_error"], 1)
            self.assertLessEqual(evidence["max_cut_error_ms"], 50)
            self.assertLessEqual(-9, evidence["duck_plateau_db"])
            self.assertLessEqual(evidence["duck_plateau_db"], -6)
            self.assertEqual(set(evidence["active_frames"]), {"iris", "twin"})
            d = json.loads((out / evidence["dialogue"]).read_text(encoding="utf-8"))
            first, second = (d["tracks"][role]["mouth_track_24fps"] for role in ("iris", "twin"))
            self.assertEqual((len(first), len(second)), (288, 288))
            self.assertTrue(any(a != "closed" and b == "closed" for a, b in zip(first, second)))
            self.assertTrue(any(b != "closed" and a == "closed" for a, b in zip(first, second)))
            self.assertFalse(any(a != "closed" and b != "closed" for a, b in zip(first, second)))
            with wave.open(str(out / evidence["mix"]), "rb") as w:
                self.assertEqual((w.getframerate(), w.getnframes(), w.getnchannels(), w.getsampwidth()),
                                 (24000, 288000, 2, 2))
            for name, digest in evidence["sha256"].items():
                self.assertEqual(hashlib.sha256((out / name).read_bytes()).hexdigest(), digest, name)
            self.assertEqual(len(evidence["sha256"]), 8)
            repeated = self._run_producer(out)
            self.assertEqual(repeated.returncode, 2, (repeated.stdout, repeated.stderr))
            self.assertEqual(marker.read_bytes(), before)

    def test_evidence_retains_exact_d_meter_values_after_pcm_remeasurement(self):
        from scripts.produce_g18_audio_evidence import receipt_levels

        d = {"integrated_lufs": -14., "true_peak_dbtp": -1.2}
        self.assertEqual(receipt_levels(d, -14. + .5e-6, -1.2 - .5e-6), (-14., -1.2))
        with self.assertRaisesRegex(ValueError, "claims disagree"):
            receipt_levels(d, -14. + 2e-6, -1.2)
        with self.assertRaisesRegex(ValueError, "claims disagree"):
            receipt_levels({"integrated_lufs": -14., "true_peak_dbtp": -.9999998}, -14., -1.0000002)
        with self.assertRaisesRegex(ValueError, "PCM failed"):
            receipt_levels(d, -14., -.99)

    def test_casefold_colliding_role_ids_fail_before_any_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp).resolve() / "no_evidence"
            run = self._run_producer(out, "--primary-id", "iris", "--secondary-id", "IRIS")
            self.assertEqual(run.returncode, 2, (run.stdout, run.stderr))
            self.assertIn("two distinct", run.stderr)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
