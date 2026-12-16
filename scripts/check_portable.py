#!/usr/bin/env python3
"""Cross-platform (Linux Dot Cloud Sandbox & Windows) single-command gate for muse-wish-studio.

Isomorphic to `check.ps1`:
  [1/5] git diff --check
  [2/5] Python AST, .codex/config.toml & PowerShell syntax verification
  [3/5] JS syntax + CC0 recordings + 12 genre packs + Phase 2 lock preflight
  [4/5] Offline unit test suite from isolated system temp CWD
  [5/5] Bytecode & source-repo hygiene check (zero `__pycache__` / `*.pyc` / `projects` / `.musewish-control`)
"""

from __future__ import annotations

import argparse
import ast
import os
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path

sys.dont_write_bytecode = True
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SKIP_WALK_DIRS = frozenset({".git", ".venv", ".venv-gpu", ".phase2_models", ".cache", "node_modules", "target"})
FORBIDDEN_WORKTREE_DIRS = ("projects", ".musewish-control", "_handoff")
JS_PREFLIGHT_TARGETS = (
    "frontend/studio.js",
    "frontend/web_synth.js",
    "frontend/mv_exporter.js",
    "frontend/performance.js",
    "frontend/capture.js",
    "plugin/server/index.mjs",
    "plugin/scripts/build-ui.mjs",
    "plugin/tests/smoke_mcp.mjs",
)

PS_AST_CHECK_SCRIPT = r"""
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$root = $env:CHECK_PROJECT_ROOT
$psFiles = @(Get-ChildItem -LiteralPath $root -Recurse -Filter "*.ps1" -File)
foreach ($file in $psFiles) {
    $tokens = $null
    $parseErrors = $null
    [void][System.Management.Automation.Language.Parser]::ParseFile($file.FullName, [ref]$tokens, [ref]$parseErrors)
    if ($null -ne $parseErrors -and $parseErrors.Count -gt 0) {
        $firstErr = $parseErrors[0]
        throw "PowerShell syntax error in '$($file.FullName)' at line $($firstErr.Extent.StartLineNumber): $($firstErr.Message)"
    }
}
"""


def _run_checked(cmd: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None, quiet: bool = False) -> None:
    proc = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        env=env,
        stdout=subprocess.PIPE if quiet else None,
        stderr=subprocess.STDOUT if quiet else None,
        text=True,
    )
    if proc.returncode != 0:
        if quiet and proc.stdout:
            sys.stderr.write(proc.stdout)
        raise RuntimeError(f"Command failed (exit {proc.returncode}): {' '.join(cmd)}")


def _verify_syntax_and_codex_config(root: Path) -> None:
    py_count = 0
    ps_files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_WALK_DIRS]
        base = Path(dirpath)
        for fname in filenames:
            fpath = base / fname
            if fname.endswith(".py"):
                source = fpath.read_text(encoding="utf-8")
                ast.parse(source, filename=str(fpath))
                py_count += 1
            elif fname.endswith(".ps1"):
                raw = fpath.read_bytes()
                if b"\x00" in raw:
                    raise RuntimeError(f"NUL byte detected in PowerShell script: {fpath}")
                raw.decode("utf-8")
                ps_files.append(fpath)

    codex_cfg = root / ".codex" / "config.toml"
    if codex_cfg.is_file():
        parsed = tomllib.loads(codex_cfg.read_text(encoding="utf-8"))
        env_set = parsed.get("shell_environment_policy", {}).get("set", {})
        if env_set.get("PYTHONDONTWRITEBYTECODE") != "1":
            raise RuntimeError(f"{codex_cfg} must enforce PYTHONDONTWRITEBYTECODE = '1'")
        fallbacks = parsed.get("project_doc_fallback_filenames", [])
        if "PROJECT_RULES.md" not in fallbacks:
            raise RuntimeError(f"{codex_cfg} must include 'PROJECT_RULES.md' in project_doc_fallback_filenames")

    ps_bin = shutil.which("pwsh") or shutil.which("powershell")
    if ps_files and ps_bin:
        env = {**os.environ, "CHECK_PROJECT_ROOT": str(root)}
        proc = subprocess.run(
            [ps_bin, "-NoProfile", "-NonInteractive", "-Command", "-"],
            input=PS_AST_CHECK_SCRIPT,
            env=env,
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"PowerShell AST verification failed:\n{proc.stderr or proc.stdout}")
        print(f"      Verified {py_count} Python ASTs and {len(ps_files)} PowerShell ASTs.")
    else:
        print(f"      Verified {py_count} Python ASTs and {len(ps_files)} PowerShell UTF-8 scripts (pwsh not installed).")


def _verify_bytecode_and_worktree_hygiene(root: Path) -> None:
    pycache_dirs: list[Path] = []
    pyc_files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        if "__pycache__" in dirnames:
            pycache_dirs.append(Path(dirpath) / "__pycache__")
        dirnames[:] = [d for d in dirnames if d not in SKIP_WALK_DIRS and d != "__pycache__"]
        for fname in filenames:
            if fname.endswith((".pyc", ".pyo")):
                pyc_files.append(Path(dirpath) / fname)

    if pycache_dirs or pyc_files:
        raise RuntimeError(
            f"Bytecode residue detected under '{root}' "
            f"(__pycache__={len(pycache_dirs)}, pyc/pyo={len(pyc_files)}). Always invoke Python with -B."
        )
    for forbidden in FORBIDDEN_WORKTREE_DIRS:
        if (root / forbidden).exists():
            raise RuntimeError(
                f"Worktree hygiene violation: '{forbidden}' must not exist inside source repository '{root}'."
            )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Portable single-command verification gate for muse-wish-studio")
    parser.add_argument("--skip-preflight", action="store_true", help="Skip JS syntax, CC0, genre pack, and Phase 2 lock preflight")
    args = parser.parse_args(argv)

    t0 = time.perf_counter()
    print(f"[1/5] git diff --check ({PROJECT_ROOT})")
    _run_checked(["git", "-C", str(PROJECT_ROOT), "diff", "--check"])

    print("[2/5] Python AST, .codex/config.toml & PowerShell syntax verification")
    _verify_syntax_and_codex_config(PROJECT_ROOT)

    with tempfile.TemporaryDirectory(prefix="mws_check_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        isolated_data = tmp_path / "data"
        isolated_projects = isolated_data / "projects"
        isolated_control = tmp_path / "control"
        isolated_projects.mkdir(parents=True, exist_ok=True)
        isolated_control.mkdir(parents=True, exist_ok=True)

        env = {
            **os.environ,
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONPATH": str(PROJECT_ROOT),
            "MUSEWISH_DATA_ROOT": str(isolated_data),
            "MUSEWISH_PROJECTS_DIR": str(isolated_projects),
            "MUSEWISH_CONTROL_DIR": str(isolated_control),
        }

        if not args.skip_preflight:
            print("[3/5] JS syntax + CC0 recordings + 12 genre packs + Phase 2 lock preflight")
            node_bin = shutil.which("node")
            if not node_bin:
                raise RuntimeError("Node.js executable ('node') not found on PATH for JS/MCP syntax preflight.")
            _run_checked(
                [node_bin, str(PROJECT_ROOT / "plugin" / "scripts" / "check-frontends.mjs")],
                cwd=tmp_path,
                env={**env, "MUSEWISH_PYTHON": sys.executable},
            )
            for rel in JS_PREFLIGHT_TARGETS:
                full_js = PROJECT_ROOT / rel
                if not full_js.is_file():
                    raise RuntimeError(f"Expected JS preflight target missing: {full_js}")
                _run_checked([node_bin, "--check", str(full_js)], cwd=tmp_path, env=env)

            _run_checked([sys.executable, "-B", str(PROJECT_ROOT / "scripts" / "build_cc0_sample_bank.py"), "--verify"], cwd=tmp_path, env=env)
            _run_checked([sys.executable, "-B", str(PROJECT_ROOT / "studio_cli.py"), "validate-pack"], cwd=tmp_path, env=env, quiet=True)
            _run_checked([sys.executable, "-B", str(PROJECT_ROOT / "scripts" / "verify_phase2_lock.py"), "--check-install"], cwd=tmp_path, env=env, quiet=True)
        else:
            print("[3/5] Skipping preflight (--skip-preflight)")

        print("[4/5] Offline unit test suite from isolated system temp CWD")
        _run_checked(
            [
                sys.executable,
                "-B",
                "-m",
                "unittest",
                "discover",
                "-s",
                str(PROJECT_ROOT / "tests"),
                "-p",
                "test_*.py",
                "-v",
            ],
            cwd=tmp_path,
            env=env,
        )

        print("[G3] Paired pinned G1 remix verification (fader and automation, 24 trials each)", flush=True)
        _run_checked(
            [sys.executable, "-B", str(PROJECT_ROOT / "scripts" / "benchmark_remix.py"),
             "--runs", "24", "--both", "--verify-g1", "--profile-hot"],
            cwd=tmp_path,
            env=env,
        )

    print("[5/5] Bytecode & source-repo hygiene check (zero __pycache__ / *.pyc / projects / .musewish-control)")
    _verify_bytecode_and_worktree_hygiene(PROJECT_ROOT)

    elapsed = round(time.perf_counter() - t0, 2)
    print(f"[CHECK PASS] muse-wish-studio all portable gates green ({elapsed}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
