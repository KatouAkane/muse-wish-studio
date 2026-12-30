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
import re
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


_STAT_CTIME_ATTRS = frozenset({"st_ctime_ns", "st_ctime"})
_PATH_STAT_CALLS = frozenset({"lstat", "stat", "local_stat"})
_WIN_GUARD_NAMES = frozenset({"_WINDOWS", "IS_WINDOWS", "WINDOWS"})
_CSS_RULE_RE = re.compile(r"([^{}@;]+?)\{([^{}]+)\}")
_CSS_HARDCODED_LIGHT_FG_RE = re.compile(r"(?<![-\w])color\s*:\s*(?:#fff\b|#ffffff\b|#fde68a\b|white\b)", re.I)
_CSS_BG_DECL_RE = re.compile(r"(?<![-\w])background(?:-color)?\s*:\s*([^;]+)", re.I)
_CSS_TRANSITION_RE = re.compile(r"(?<![-\w])transition\s*:\s*([^;]+)", re.I)
_CSS_LIGHT_SURFACE_BGS = ("var(--cs-card", "var(--cs-muted", "var(--cs-lift", "var(--bg-", "var(--panel", "var(--mw-surface", "transparent", "none")
_CSS_ALLOW_TRANSITIONS = (".mw-splitter-grip",)


def _call_name(call: ast.Call) -> str | None:
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return None


def _stat_call_kind(node: ast.AST) -> str | None:
    if not isinstance(node, ast.Call):
        return None
    name = _call_name(node)
    if name == "fstat":
        return "fstat"
    if name in _PATH_STAT_CALLS:
        return "pathstat"
    return None


def _is_windows_guard_expr(test: ast.AST) -> bool:
    for sub in ast.walk(test):
        if isinstance(sub, ast.Constant) and sub.value == "nt":
            return True
        if isinstance(sub, ast.Name) and sub.id in _WIN_GUARD_NAMES:
            return True
        if isinstance(sub, ast.Attribute) and sub.attr in ("platform", "system"):
            return True
    return False


def _is_windows_guarded(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> bool:
    cur = parents.get(node)
    while cur is not None:
        if isinstance(cur, (ast.If, ast.IfExp)) and _is_windows_guard_expr(cur.test):
            return True
        if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Module)):
            break
        cur = parents.get(cur)
    return False


def find_ntfs_stat_ctime_violations(source: str, filename: str) -> list[str]:
    """Detect unguarded cross-kind lstat/stat vs fstat st_ctime_ns comparisons (Windows NTFS trap)."""
    tree = ast.parse(source, filename=filename)
    parents: dict[ast.AST, ast.AST] = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[child] = parent

    unguarded_helpers: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            params = {a.arg for a in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)}
            for sub in ast.walk(node):
                if (
                    isinstance(sub, ast.Attribute)
                    and sub.attr in _STAT_CTIME_ATTRS
                    and isinstance(sub.value, ast.Name)
                    and sub.value.id in params
                    and not _is_windows_guarded(sub, parents)
                ):
                    unguarded_helpers.add(node.name)
                    break

    violations: list[str] = []
    scopes: list[ast.AST] = [tree] + [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    for scope in scopes:
        var_kinds: dict[str, set[str]] = {}
        for sub in ast.walk(scope):
            if isinstance(sub, ast.Assign):
                kind = _stat_call_kind(sub.value)
                if kind:
                    for tgt in sub.targets:
                        if isinstance(tgt, ast.Name):
                            var_kinds.setdefault(tgt.id, set()).add(kind)
            elif isinstance(sub, (ast.AnnAssign, ast.NamedExpr)):
                kind = _stat_call_kind(sub.value) if sub.value is not None else None
                if kind and isinstance(sub.target, ast.Name):
                    var_kinds.setdefault(sub.target.id, set()).add(kind)

        def expr_kinds(expr: ast.AST) -> set[str]:
            direct = _stat_call_kind(expr)
            if direct:
                return {direct}
            if isinstance(expr, ast.Name):
                return set(var_kinds.get(expr.id, ()))
            return set()

        helper_kinds: dict[str, set[str]] = {}
        helper_lines: dict[str, int] = {}
        for sub in ast.walk(scope):
            if isinstance(sub, ast.Call):
                cname = _call_name(sub)
                if cname in unguarded_helpers:
                    for arg in sub.args:
                        ks = expr_kinds(arg)
                        if ks:
                            helper_kinds.setdefault(cname, set()).update(ks)
                            helper_lines.setdefault(cname, getattr(sub, "lineno", 0))
            elif isinstance(sub, (ast.Compare, ast.Set, ast.Tuple, ast.List)):
                found: set[str] = set()
                for inner in ast.walk(sub):
                    if (
                        isinstance(inner, ast.Attribute)
                        and inner.attr in _STAT_CTIME_ATTRS
                        and not _is_windows_guarded(inner, parents)
                    ):
                        found.update(expr_kinds(inner.value))
                if {"fstat", "pathstat"}.issubset(found):
                    violations.append(
                        f"{filename}:{getattr(sub, 'lineno', 0)} unguarded lstat/stat vs fstat st_ctime_ns comparison"
                    )
            elif isinstance(sub, (ast.SetComp, ast.ListComp, ast.GeneratorExp)):
                has_unguarded = any(
                    isinstance(inner, ast.Attribute)
                    and inner.attr in _STAT_CTIME_ATTRS
                    and not _is_windows_guarded(inner, parents)
                    for inner in ast.walk(sub.elt)
                )
                if has_unguarded:
                    comp_kinds: set[str] = set()
                    for gen in sub.generators:
                        if isinstance(gen.iter, (ast.Tuple, ast.List, ast.Set)):
                            for el in gen.iter.elts:
                                comp_kinds.update(expr_kinds(el))
                    if {"fstat", "pathstat"}.issubset(comp_kinds):
                        violations.append(
                            f"{filename}:{getattr(sub, 'lineno', 0)} unguarded lstat/stat vs fstat st_ctime_ns comprehension"
                        )
        for hname, ks in helper_kinds.items():
            if {"fstat", "pathstat"}.issubset(ks):
                violations.append(
                    f"{filename}:{helper_lines[hname]} helper '{hname}' compares unguarded st_ctime_ns across lstat/stat and fstat"
                )
    return sorted(set(violations))


def find_css_theme_violations(
    css_text: str,
    filename: str,
    *,
    allow_color_selectors: tuple[str, ...] = (),
    allow_transition_selectors: tuple[str, ...] = _CSS_ALLOW_TRANSITIONS,
) -> list[str]:
    """Detect light-surface hardcoded #fff/#fde68a text and unsynced background-without-color transitions."""
    stripped = re.sub(r"/\*[\s\S]*?\*/", "", css_text)
    violations: list[str] = []
    for match in _CSS_RULE_RE.finditer(stripped):
        sel = " ".join(match.group(1).split())
        body = match.group(2)
        if _CSS_HARDCODED_LIGHT_FG_RE.search(body) and sel not in allow_color_selectors:
            bg_m = _CSS_BG_DECL_RE.search(body)
            bg_val = bg_m.group(1).strip() if bg_m else ""
            is_pale_yellow = "#fde68a" in body.lower()
            is_light_or_missing_bg = (not bg_val) or any(tok in bg_val for tok in _CSS_LIGHT_SURFACE_BGS)
            if is_light_or_missing_bg or (is_pale_yellow and not re.search(r"rgba\(\s*(?:[0-4]?\d)\s*,|#[0-3]", bg_val)):
                violations.append(
                    f"{filename} [{sel}] hardcoded light/yellow foreground without explicit dark background (bg={bg_val or 'NONE'})"
                )
        tr_m = _CSS_TRANSITION_RE.search(body)
        if tr_m and sel not in allow_transition_selectors:
            tval = tr_m.group(1)
            if re.search(r"\bbackground(?:-color)?\b", tval, re.I) and not re.search(r"(?<![-\w])color\b", tval, re.I):
                violations.append(
                    f"{filename} [{sel}] transition animates background without syncing color ({tval.strip()})"
                )
    return violations


def _verify_syntax_and_codex_config(root: Path) -> None:
    py_count = 0
    ps_files: list[Path] = []
    ntfs_violations: list[str] = []
    css_violations: list[str] = []
    self_path = Path(__file__).resolve()
    css_targets = {
        (root / "frontend" / "styles.css").resolve(),
        (root / "plugin" / "src" / "app-styles.css").resolve(),
    }
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_WALK_DIRS]
        base = Path(dirpath)
        for fname in filenames:
            fpath = base / fname
            if fname.endswith(".py"):
                source = fpath.read_text(encoding="utf-8")
                ast.parse(source, filename=str(fpath))
                if fpath.resolve() != self_path and "tests" not in fpath.relative_to(root).parts:
                    ntfs_violations.extend(find_ntfs_stat_ctime_violations(source, str(fpath.relative_to(root))))
                py_count += 1
            elif fname.endswith(".css") and fpath.resolve() in css_targets:
                css_violations.extend(
                    find_css_theme_violations(fpath.read_text(encoding="utf-8"), str(fpath.relative_to(root)))
                )
            elif fname.endswith(".ps1"):
                raw = fpath.read_bytes()
                if b"\x00" in raw:
                    raise RuntimeError(f"NUL byte detected in PowerShell script: {fpath}")
                raw.decode("utf-8")
                ps_files.append(fpath)

    if ntfs_violations:
        raise RuntimeError("Windows NTFS lstat/fstat st_ctime_ns trap detected:\n  " + "\n  ".join(ntfs_violations))
    if css_violations:
        raise RuntimeError("Static CSS theme hygiene violation detected:\n  " + "\n  ".join(css_violations))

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
