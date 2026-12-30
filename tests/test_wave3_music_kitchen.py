"""Offline contract tests for the Wave 3 Colab kitchen."""
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from studio_core.colab_music_kitchen import (
    colab_cli_commands, compile_colab_music_kitchen, kitchen_notebook, kitchen_script,
)


def realtime(**kwargs):
    return compile_colab_music_kitchen("magenta_realtime", prompt="jazz", duration_sec=30, **kwargs)


class RealtimeTests(unittest.TestCase):
    def test_defaults(self):
        job = realtime()
        self.assertEqual(job["schema_version"], "musewish-colab-kitchen/1")
        self.assertEqual(job["license"], "Apache-2.0 / Weights CC-BY-4.0")
        self.assertEqual(job["operation"], "realtime_accompaniment")
        self.assertEqual(job["steering_mode"], "text")
        self.assertEqual(job["lyrics_lines"], [])
        self.assertIs(job["overnight_auto_teardown"], False)
        self.assertNotIn("unassign", kitchen_script(job))

    def test_modes(self):
        for tier, bpm in (("L4", 40), ("A100", 240)):
            for mode in ("audio", "hybrid", "midi", "text"):
                seed = "A_9-" * 24 + ".wav" if mode in ("audio", "hybrid") else None
                job = realtime(tier=tier, operation="jam_stream", steering_mode=mode,
                               seed_wav=seed, bpm=bpm, lyrics_lines=[])
                self.assertEqual(job["compute"]["tier"], tier)
                self.assertEqual((job["steering_mode"], job["bpm"], job.get("seed_wav")), (mode, bpm, seed))
                self.assertEqual(job["output"], "jam_stream.wav")

    def test_invalid_profiles(self):
        for bad in (dict(tier="8GB"), dict(steering_mode=""), dict(steering_mode="Audio"),
                    dict(steering_mode="audio"), dict(steering_mode="hybrid"), dict(operation="song"),
                    dict(lyrics_lines=["a"]), dict(operation="jam_stream", lyrics_lines=["a"])):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                realtime(**bad)

    def test_bpm(self):
        for bpm in (39, 241, True, 100.0, "120"):
            with self.subTest(bpm=bpm), self.assertRaises(ValueError):
                realtime(bpm=bpm)

    def test_seed(self):
        for name in ("../a.wav", r"..\a.wav", "a.wav\n", "", "a.WAV", 1, "x"*97 + ".wav", "a;b.wav"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                realtime(seed_wav=name)

    def test_kernel_failure_teardown(self):
        for overnight in (False, True):
            job = realtime(overnight_auto_teardown=overnight)
            script = "".join(kitchen_notebook(job)["cells"][1]["source"])
            self.assertEqual(script, kitchen_script(job))
            worker = Mock(side_effect=RuntimeError("worker failed"))
            runtime = Mock()
            with patch.dict(sys.modules, {"google.colab": SimpleNamespace(runtime=runtime)}):
                with self.assertRaisesRegex(RuntimeError, "worker failed"):
                    exec(script, {"music_workers": {"magenta_realtime": worker}})
            worker.assert_called_once_with(job)
            self.assertEqual(runtime.unassign.call_count, int(overnight))

    def test_legacy(self):
        board = dict(fps=24, duration_frames=24, events=[dict(start_frame=0, duration_frames=1, prompt="tap")])
        for engine in ("ace_step_1_5", "diffrhythm_2", "heartmula", "mmaudio"):
            args = dict(storyboard=board) if engine == "mmaudio" else dict(prompt="pop", duration_sec=30)
            job = compile_colab_music_kitchen(engine, **args)
            self.assertFalse({"steering_mode", "seed_wav", "bpm"} & job.keys())
            self.assertEqual(job, compile_colab_music_kitchen(engine, **args, steering_mode=None,
                                                            bpm=None, seed_wav=None))
            for extra in (dict(steering_mode="text"), dict(bpm=100), dict(seed_wav="a.wav")):
                with self.subTest(engine=engine, extra=extra), self.assertRaises(ValueError):
                    compile_colab_music_kitchen(engine, **args, **extra)

    def test_commands(self):
        job = realtime(tier="A100")
        expected = colab_cli_commands(job)
        self.assertEqual(expected[0], "colab upload -s muse-a100 'run_kitchen.py' '/content/run_kitchen.py'")
        self.assertIn("$LASTEXITCODE", expected[1])
        self.assertEqual(expected[-1], "'%run -i /content/run_kitchen.py' | colab exec -s muse-a100")
        job.update(prompt="sensitive", overnight_auto_teardown=True)
        self.assertEqual(colab_cli_commands(job), expected)
        self.assertIn("jam-2.py", colab_cli_commands(realtime(), script_name="jam-2.py")[0])
        job["compute"]["tier"] = "L4; exit"
        with self.assertRaises(ValueError):
            colab_cli_commands(job)

    def test_script_names(self):
        for name in ("../a.py", r"..\a.py", "-a.py", "a.py\n", "a;b.py", "x'.py", "a.ps1",
                     "CON.py", "lpt1.py", "", "a"*97 + ".py", None):
            with self.subTest(name=name), self.assertRaises(ValueError):
                colab_cli_commands(realtime(), script_name=name)
