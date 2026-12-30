"""Wave 2.5 D1/D2/D3 regression tests: NTFS st_ctime_ns scanner, CSS hygiene, and Lyrics tab Chromium QA."""
from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
ESBUILD = ROOT / "plugin" / "node_modules" / "esbuild"


def _load_check_portable():
    spec = importlib.util.spec_from_file_location("muse_check_portable", ROOT / "scripts" / "check_portable.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def _find_chromium() -> str | None:
    for name in ("msedge", "google-chrome", "chromium", "chromium-browser"):
        hit = shutil.which(name)
        if hit:
            return hit
    for env_key in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        base = os.environ.get(env_key)
        if not base:
            continue
        for rel in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
            cand = Path(base) / rel
            if cand.is_file():
                return str(cand)
    return None


class TestWave25LyricsAndGates(unittest.TestCase):
    def test_ntfs_ctime_scanner_catches_unguarded_cross_stat_and_allows_nt_guard(self):
        mod = _load_check_portable()
        buggy = (
            "import os\n"
            "def read(p, fd):\n"
            "    a = p.lstat()\n"
            "    b = os.fstat(fd)\n"
            "    return a.st_ctime_ns == b.st_ctime_ns\n"
        )
        safe = (
            "import os\n"
            "def read(p, fd):\n"
            "    a = os.fstat(fd)\n"
            "    b = os.fstat(fd)\n"
            "    return a.st_ctime_ns == b.st_ctime_ns\n"
        )
        self.assertTrue(mod.find_ntfs_stat_ctime_violations(buggy, "buggy.py"))
        self.assertEqual(mod.find_ntfs_stat_ctime_violations(safe, "safe.py"), [])

    def test_css_scanner_catches_light_white_yellow_and_unsynced_transition(self):
        mod = _load_check_portable()
        bad_css = (
            ".card { background: var(--mw-surface); color: #fff; }\n"
            ".warn { color: #fde68a; }\n"
            ".pill { background: var(--bg-panel); color: var(--text-primary); transition: background-color 0.14s ease; }\n"
        )
        self.assertEqual(len(mod.find_css_theme_violations(bad_css, "bad.css")), 3)
        for rel in ("frontend/styles.css", "plugin/src/app-styles.css"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertEqual(mod.find_css_theme_violations(text, rel), [])

    @unittest.skipUnless(NODE and ESBUILD.is_dir(), "Node/esbuild unavailable")
    def test_lyrics_tab_renders_cleanly_in_chromium(self):
        chrome = _find_chromium()
        if not chrome:
            self.skipTest("Chromium/Edge executable unavailable")
        result = subprocess.run(
            [NODE, str(ROOT / "tests" / "wave25_lyrics_chromium.cjs"), chrome],
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=90,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("WAVE25_LYRICS_BROWSER_PASS", result.stdout)


if __name__ == "__main__":
    unittest.main()
