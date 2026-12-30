"""Structural privacy & portability hygiene gate (no hardcoded personal paths/secrets)."""
from __future__ import annotations

import re
import subprocess
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

ALLOWED_USERS = {
    "user", "username", "yourname", "your_name", "example", "alice",
    "bob", "testuser", "demo", "ci", "runner", "runneradmin",
}
WIN_USER_RE = re.compile(r"(?i)\b[a-z]:(?:\\+|/)users(?:\\+|/)([^\\/<>\s\"'`;,)\]]+)")
MAC_USER_RE = re.compile(r"(?<![A-Za-z0-9_])/Users/([A-Za-z0-9._-]+)(?:/|$)")
SECRET_PATTERNS = (
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b"),
    re.compile(r"\bsk-(?:proj-|live-)?[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bhf_[A-Za-z0-9]{20,}\b"),
    re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?" + r"PRIVATE KEY-----"),
)
TEXT_EXTS = {
    ".py", ".ps1", ".sh", ".js", ".mjs", ".ts", ".json", ".yml", ".yaml",
    ".md", ".txt", ".html", ".css", ".svg", ".toml", ".bat", ".cmd",
}


class TestPrivacyHygieneGate(unittest.TestCase):
    def test_zero_hardcoded_user_paths_or_secrets(self) -> None:
        res = subprocess.run(
            ["git", "ls-files"],
            cwd=str(REPO_ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            check=True,
        )
        violations: list[str] = []
        for rel in (ln.strip() for ln in res.stdout.splitlines() if ln.strip()):
            fp = REPO_ROOT / rel
            if not fp.is_file():
                continue
            if fp.suffix.lower() not in TEXT_EXTS and not fp.name.startswith("."):
                continue
            text = fp.read_text(encoding="utf-8", errors="replace")
            for idx, line in enumerate(text.splitlines(), 1):
                for pat in SECRET_PATTERNS:
                    if pat.search(line):
                        violations.append(f"{rel}:{idx}: secret pattern")
                for m in WIN_USER_RE.finditer(line):
                    u = m.group(1).strip().lower()
                    if u and u not in ALLOWED_USERS and not u.startswith(("<", "$", "%")):
                        violations.append(f"{rel}:{idx}: hardcoded Windows user path")
                for m in MAC_USER_RE.finditer(line):
                    u = m.group(1).strip().lower()
                    if u and u not in ALLOWED_USERS:
                        violations.append(f"{rel}:{idx}: hardcoded macOS user path")
        self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()
