"""Fail-Closed Verifier for Phase 2 Local 8GB GPU Pinned Dependencies, Commits & Weight Digests (MIT)."""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any

_COMMIT_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_DEFAULT_HF_FALLBACK_MIRROR = "https://hf-mirror.com"


def load_lock(lock_path: Path) -> dict[str, Any]:
    if not lock_path.is_file():
        raise FileNotFoundError(f"Phase 2 lock manifest missing: {lock_path}")
    data = json.loads(lock_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "pinned_packages" not in data or "pinned_repositories" not in data:
        raise ValueError("Invalid phase2_lock.json structure.")
    return data


def format_pip_specs(lock: dict[str, Any], group: str) -> list[str]:
    specs: list[str] = []
    for pkg_name, meta in lock["pinned_packages"].items():
        if meta.get("group") != group:
            continue
        ver = str(meta.get("version", "")).strip()
        if not ver:
            raise ValueError(f"Package '{pkg_name}' missing pinned exact version in lockfile.")
        extras = meta.get("extras") or []
        ext_part = f"[{','.join(extras)}]" if extras else ""
        specs.append(f"{pkg_name}{ext_part}=={ver}")
    return specs


def verify_installed_packages(lock: dict[str, Any], groups: list[str] | None = None) -> list[str]:
    """Verifies installed Python package versions strictly match pinned versions (base version for +cu wheels)."""
    errors: list[str] = []
    for pkg_name, meta in lock["pinned_packages"].items():
        if groups and meta.get("group") not in groups:
            continue
        expected = str(meta.get("version", "")).strip()
        try:
            installed = importlib.metadata.version(pkg_name)
        except importlib.metadata.PackageNotFoundError:
            errors.append(f"Package '{pkg_name}' not installed (expected =={expected}).")
            continue
        installed_base = installed.split("+", 1)[0]
        if installed_base != expected:
            errors.append(
                f"Version mismatch for '{pkg_name}': installed '{installed}' != pinned '{expected}'."
            )
    return errors


def verify_alchemy_runtime() -> list[str]:
    """Verifies clean commercial alchemy imports, ONNX backend binding, and absence of copyleft MP3 encoders."""
    errors: list[str] = []
    if importlib.util.find_spec("lameenc") is not None:
        errors.append("Disallowed copyleft package 'lameenc' is present in GPU virtual environment.")
    try:
        importlib.metadata.version("lameenc")
        errors.append("Disallowed copyleft package metadata 'lameenc' is installed in GPU virtual environment.")
    except importlib.metadata.PackageNotFoundError:
        pass

    try:
        import torch  # noqa: F401
        import torchaudio  # noqa: F401
        from demucs.apply import apply_model  # noqa: F401
        from demucs.pretrained import get_model  # noqa: F401
    except Exception as exc:
        errors.append(f"Failed importing PyTorch/Demucs clean runtime: {type(exc).__name__}: {exc}")

    try:
        import basic_pitch
        from basic_pitch.inference import predict  # noqa: F401

        model_path = Path(basic_pitch.ICASSP_2022_MODEL_PATH)
        if model_path.name != "nmp.onnx" or not model_path.is_file():
            errors.append(f"BasicPitch did not bind to built-in ONNX model ('nmp.onnx'): got {model_path}")
    except Exception as exc:
        errors.append(f"Failed importing BasicPitch ONNX runtime: {type(exc).__name__}: {exc}")

    return errors


def verify_repo_and_weights(
    repo_name: str,
    meta: dict[str, Any],
    repo_dir: Path,
) -> list[str]:
    """Verifies pinned 40-char commit SHA, repository HEAD, LICENSE keywords, and weight SHA-256 digests."""
    errors: list[str] = []
    pinned_commit = str(meta.get("pinned_commit", "")).strip().lower()
    if not _COMMIT_SHA_RE.match(pinned_commit):
        return [
            f"Repository '{repo_name}' ({meta.get('spdx_license')}) has no audited 40-char pinned_commit in "
            "phase2_lock.json; refusing unpinned floating branch install."
        ]

    if not repo_dir.is_dir():
        return [f"Repository directory missing for '{repo_name}': {repo_dir}"]

    proc = subprocess.run(
        ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    head_sha = proc.stdout.strip().lower()
    if proc.returncode != 0 or head_sha != pinned_commit:
        errors.append(
            f"Commit mismatch for '{repo_name}': HEAD='{head_sha or 'unknown'}' != pinned '{pinned_commit}'."
        )

    lic_candidates = [repo_dir / "LICENSE", repo_dir / "LICENSE.txt", repo_dir / "LICENSE.md"]
    lic_file = next((p for p in lic_candidates if p.is_file()), None)
    if lic_file is None:
        errors.append(f"Missing LICENSE file in '{repo_name}' (expected {meta.get('spdx_license')}).")
    else:
        lic_text = lic_file.read_text(encoding="utf-8", errors="ignore")
        keywords = meta.get("license_keywords") or []
        if keywords and not any(kw.lower() in lic_text.lower() for kw in keywords):
            errors.append(
                f"License verification failed for '{repo_name}': expected {meta.get('spdx_license')} keywords {keywords}."
            )

    for sub_rel, sub_meta in (meta.get("submodules") or {}).items():
        sub_commit = str(sub_meta.get("pinned_commit", "")).strip().lower()
        sub_dir = (repo_dir / sub_rel).resolve()
        if not sub_dir.is_relative_to(repo_dir.resolve()) or not (sub_dir / ".git").exists():
            errors.append(f"Pinned submodule missing for '{repo_name}/{sub_rel}'.")
            continue
        sub_proc = subprocess.run(
            ["git", "-C", str(sub_dir), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        sub_head = sub_proc.stdout.strip().lower()
        if sub_proc.returncode != 0 or sub_head != sub_commit:
            errors.append(
                f"Submodule commit mismatch for '{repo_name}/{sub_rel}': HEAD='{sub_head}' != pinned '{sub_commit}'."
            )
        sub_lic = next((p for p in (sub_dir / "LICENSE", sub_dir / "LICENSE.txt", sub_dir / "LICENSE.md") if p.is_file()), None)
        if sub_lic is None:
            errors.append(f"Missing LICENSE file in submodule '{repo_name}/{sub_rel}'.")
        else:
            s_txt = sub_lic.read_text(encoding="utf-8", errors="ignore")
            s_kw = sub_meta.get("license_keywords") or []
            if s_kw and not any(kw.lower() in s_txt.lower() for kw in s_kw):
                errors.append(f"Submodule license verification failed for '{repo_name}/{sub_rel}'.")

    weights_map = meta.get("weights_sha256") or {}
    if not isinstance(weights_map, dict) or not weights_map:
        errors.append(
            f"Repository '{repo_name}' has no pinned weight SHA-256 digests in phase2_lock.json; "
            "refusing unverified weights."
        )
    else:
        for rel_weight, expected_sha in weights_map.items():
            exp_low = str(expected_sha).strip().lower()
            if not _SHA256_RE.match(exp_low):
                errors.append(f"Invalid SHA-256 format for '{repo_name}/{rel_weight}'.")
                continue
            wpath = (repo_dir / meta["weight_source"]["local_dir"] / rel_weight).resolve()
            if not wpath.is_relative_to(repo_dir.resolve()) or not wpath.is_file():
                errors.append(f"Pinned weight file missing or invalid path: '{repo_name}/{rel_weight}'.")
                continue
            digest = hashlib.sha256()
            with wpath.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            actual_sha = digest.hexdigest()
            if actual_sha != exp_low:
                errors.append(
                    f"Weight SHA-256 mismatch for '{repo_name}/{rel_weight}': {actual_sha} != {exp_low}."
                )
    return errors


def installation_blockers(lock: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    allowed = {lic.lower() for lic in lock["allowed_spdx_licenses"]}
    excluded = lock.get("excluded_repositories") or {}
    excluded_by_name: dict[str, str] = {}
    excluded_by_url: dict[str, str] = {}
    excluded_by_repo_id: dict[str, str] = {}
    if isinstance(excluded, dict):
        for ex_name, ex_meta in excluded.items():
            if not isinstance(ex_meta, dict):
                continue
            reason = str(ex_meta.get("exclusion_reason") or "excluded from commercial provisioning").strip()
            excluded_by_name[ex_name.strip().lower()] = reason
            if ex_meta.get("url"):
                excluded_by_url[str(ex_meta["url"]).strip().lower()] = reason
            if ex_meta.get("weight_repo_id"):
                excluded_by_repo_id[str(ex_meta["weight_repo_id"]).strip().lower()] = reason

    if not lock.get("pinned_repositories"):
        errors.append("No pinned_repositories configured in phase2_lock.json.")

    for name, meta in lock["pinned_repositories"].items():
        if not _COMMIT_SHA_RE.fullmatch(meta.get("pinned_commit", "")):
            errors.append(f"{name}: missing audited commit; floating branch clone is blocked.")
        if meta.get("install_blocker"):
            errors.append(f"{name}: {meta['install_blocker']}")
        source = meta.get("weight_source") or {}
        matched_exclusion = (
            excluded_by_name.get(name.strip().lower())
            or excluded_by_url.get(str(meta.get("url", "")).strip().lower())
            or excluded_by_repo_id.get(str(source.get("repo_id", "")).strip().lower())
        )
        if matched_exclusion:
            errors.append(f"{name}: {matched_exclusion}")
        if (
            meta.get("spdx_license", "").lower() not in allowed
            or source.get("license", "").lower() not in allowed
        ):
            errors.append(f"{name}: source or weight license outside the commercial allowlist.")
        if not source.get("repo_id") or not _COMMIT_SHA_RE.fullmatch(source.get("revision", "")):
            errors.append(f"{name}: missing pinned weight snapshot.")
        if source.get("modelscope_repo_id") and not _COMMIT_SHA_RE.fullmatch(source.get("modelscope_revision", "")):
            errors.append(f"{name}: modelscope_repo_id requires a 40-char pinned modelscope_revision.")
        weights = meta.get("weights_sha256") or {}
        if not weights or any(not _SHA256_RE.fullmatch(value) for value in weights.values()):
            errors.append(f"{name}: missing or invalid SHA-256 digest.")
        for sub_rel, sub_meta in (meta.get("submodules") or {}).items():
            if not _COMMIT_SHA_RE.fullmatch(sub_meta.get("pinned_commit", "")):
                errors.append(f"{name}/{sub_rel}: missing audited 40-char submodule commit.")
            if sub_meta.get("spdx_license", "").lower() not in allowed:
                errors.append(f"{name}/{sub_rel}: submodule license outside the commercial allowlist.")
        for entry in [source.get("local_dir", ""), *weights, *(meta.get("submodules") or {}).keys()]:
            path = Path(entry)
            if not path.parts or path.anchor or ".." in path.parts:
                errors.append(f"{name}: invalid weight path {entry!r}.")
    return errors


def verify_all_repositories(lock: dict[str, Any], models_dir: Path) -> list[str]:
    """Verifies already-synced repositories, licenses, and weight SHA-256 digests offline."""
    errors = installation_blockers(lock)
    if errors:
        return errors
    all_errors: list[str] = []
    for repo_name, meta in lock["pinned_repositories"].items():
        all_errors.extend(verify_repo_and_weights(repo_name, meta, models_dir / repo_name))
    return all_errors


def _file_matches_sha256(path: Path, expected_hex: str) -> bool:
    if not path.is_file():
        return False
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest() == expected_hex.lower()


def _stream_pinned_url_to_file(url: str, target_file: Path, expected_sha256: str) -> None:
    target_file.parent.mkdir(parents=True, exist_ok=True)
    if _file_matches_sha256(target_file, expected_sha256):
        return
    part_file = target_file.with_name(f".{target_file.name}.part")
    digest = hashlib.sha256()
    req = urllib.request.Request(url, headers={"User-Agent": "MuseWish-Phase2-Verifier/2.0"})
    try:
        with urllib.request.urlopen(req, timeout=120) as resp, part_file.open("wb") as out:
            while True:
                chunk = resp.read(2 * 1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                digest.update(chunk)
        actual = digest.hexdigest()
        if actual != expected_sha256.lower():
            part_file.unlink(missing_ok=True)
            raise ValueError(f"SHA-256 mismatch downloading {url}: {actual} != {expected_sha256.lower()}")
        part_file.replace(target_file)
    except BaseException:
        part_file.unlink(missing_ok=True)
        raise


def _download_pinned_snapshot(source: dict[str, Any], weights_map: dict[str, str], destination: Path) -> None:
    from huggingface_hub import snapshot_download

    repo_id = str(source["repo_id"])
    revision = str(source["revision"])
    configured_endpoint = os.environ.get("HF_ENDPOINT", "").strip() or None
    prefer_modelscope = os.environ.get("MUSEWISH_PREFER_MODELSCOPE", "").strip() == "1"

    if not prefer_modelscope:
        try:
            snapshot_download(
                repo_id=repo_id,
                revision=revision,
                local_dir=destination,
                endpoint=configured_endpoint,
            )
            return
        except Exception as primary_exc:
            if configured_endpoint is not None:
                raise
            print(
                f"[WARN] Direct HuggingFace download for '{repo_id}@{revision[:10]}' failed ({type(primary_exc).__name__}); "
                "falling back to pinned mirror snapshot + SHA-256 verified weights...",
                file=sys.stderr,
            )

    fallback = os.environ.get("MUSEWISH_HF_FALLBACK_ENDPOINT", _DEFAULT_HF_FALLBACK_MIRROR).strip()
    ms_repo = str(source.get("modelscope_repo_id") or "").strip()
    ms_rev = str(source.get("modelscope_revision") or "").strip()

    if ms_repo and _COMMIT_SHA_RE.fullmatch(ms_rev):
        if fallback:
            # Fetch lightweight non-LFS config/code files from pinned HF revision while streaming LFS weights via pinned ModelScope SHA
            snapshot_download(
                repo_id=repo_id,
                revision=revision,
                local_dir=destination,
                endpoint=fallback,
                ignore_patterns=[*weights_map.keys(), ".DS_Store", "*/.DS_Store", "**/.DS_Store"],
            )
        tasks = [
            (
                f"https://www.modelscope.cn/models/{ms_repo}/resolve/{ms_rev}/{rel_weight}",
                (destination / rel_weight).resolve(),
                exp_sha,
            )
            for rel_weight, exp_sha in weights_map.items()
        ]
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            futures = [pool.submit(_stream_pinned_url_to_file, u, p, s) for u, p, s in tasks]
            for fut in concurrent.futures.as_completed(futures):
                fut.result()
        return

    if not fallback:
        raise RuntimeError(f"Unable to download '{repo_id}@{revision}' and no fallback endpoint configured.")
    snapshot_download(
        repo_id=repo_id,
        revision=revision,
        local_dir=destination,
        endpoint=fallback,
    )


def sync_and_verify_repositories(lock: dict[str, Any], models_dir: Path) -> list[str]:
    """Clones/checks out pinned commits ONLY (never floating default branches) and verifies HEAD + LICENSE + weights."""
    errors = installation_blockers(lock)
    if errors:
        return errors
    models_dir.mkdir(parents=True, exist_ok=True)
    all_errors: list[str] = []
    for repo_name, meta in lock["pinned_repositories"].items():
        pinned_commit = str(meta.get("pinned_commit", "")).strip().lower()
        if not _COMMIT_SHA_RE.match(pinned_commit):
            all_errors.append(
                f"Repository '{repo_name}' ({meta.get('spdx_license')}) lacks an audited 40-char pinned_commit; "
                "floating branch clone is blocked. Audit and pin commit + weights_sha256 in phase2_lock.json first."
            )
            continue
        repo_dir = models_dir / repo_name
        if repo_dir.is_dir() and not verify_repo_and_weights(repo_name, meta, repo_dir):
            print(f"[OK] {repo_name} already synced at {pinned_commit[:10]} with verified LICENSE and weight SHA-256 digests.")
            continue

        if not (repo_dir / ".git").exists():
            r_init = subprocess.run(["git", "init", str(repo_dir)], capture_output=True, text=True, check=False)
            if r_init.returncode != 0:
                all_errors.append(f"git init failed for '{repo_name}': {r_init.stderr.strip()}")
                continue
        r_rem = subprocess.run(
            ["git", "-C", str(repo_dir), "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            check=False,
        )
        if r_rem.returncode != 0:
            subprocess.run(
                ["git", "-C", str(repo_dir), "remote", "add", "origin", str(meta["url"])],
                capture_output=True,
                text=True,
                check=False,
            )
        elif r_rem.stdout.strip() != str(meta["url"]):
            subprocess.run(
                ["git", "-C", str(repo_dir), "remote", "set-url", "origin", str(meta["url"])],
                capture_output=True,
                text=True,
                check=False,
            )

        r_head = subprocess.run(
            ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        if r_head.returncode != 0 or r_head.stdout.strip().lower() != pinned_commit:
            r_fetch = subprocess.run(
                ["git", "-C", str(repo_dir), "fetch", "--depth", "1", "origin", pinned_commit],
                capture_output=True,
                text=True,
                check=False,
            )
            if r_fetch.returncode != 0:
                all_errors.append(f"Failed fetching pinned commit {pinned_commit} for '{repo_name}': {r_fetch.stderr.strip()}")
                continue
            r_co = subprocess.run(
                ["git", "-C", str(repo_dir), "checkout", "--detach", pinned_commit],
                capture_output=True,
                text=True,
                check=False,
            )
            if r_co.returncode != 0:
                all_errors.append(f"Failed checking out pinned commit {pinned_commit} for '{repo_name}': {r_co.stderr.strip()}")
                continue

        for sub_rel, sub_meta in (meta.get("submodules") or {}).items():
            sub_dir = (repo_dir / sub_rel).resolve()
            if not sub_dir.is_relative_to(repo_dir.resolve()):
                all_errors.append(f"Submodule path outside {repo_name}: {sub_rel}")
                continue
            sub_commit = str(sub_meta["pinned_commit"]).strip().lower()
            if not (sub_dir / ".git").exists():
                sub_dir.mkdir(parents=True, exist_ok=True)
                subprocess.run(["git", "init", str(sub_dir)], capture_output=True, text=True, check=False)
            r_srem = subprocess.run(
                ["git", "-C", str(sub_dir), "remote", "get-url", "origin"],
                capture_output=True,
                text=True,
                check=False,
            )
            if r_srem.returncode != 0:
                subprocess.run(
                    ["git", "-C", str(sub_dir), "remote", "add", "origin", str(sub_meta["url"])],
                    capture_output=True,
                    text=True,
                    check=False,
                )
            r_shead = subprocess.run(
                ["git", "-C", str(sub_dir), "rev-parse", "HEAD"],
                capture_output=True,
                text=True,
                check=False,
            )
            if r_shead.returncode != 0 or r_shead.stdout.strip().lower() != sub_commit:
                r_sf = subprocess.run(
                    ["git", "-C", str(sub_dir), "fetch", "--depth", "1", "origin", sub_commit],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if r_sf.returncode != 0:
                    all_errors.append(f"Failed fetching submodule '{repo_name}/{sub_rel}': {r_sf.stderr.strip()}")
                    continue
                subprocess.run(
                    ["git", "-C", str(sub_dir), "checkout", "--detach", sub_commit],
                    capture_output=True,
                    text=True,
                    check=False,
                )

        source = meta["weight_source"]
        destination = (repo_dir / source["local_dir"]).resolve()
        if not destination.is_relative_to(repo_dir.resolve()):
            all_errors.append(f"Weight snapshot destination outside {repo_name}.")
            continue
        try:
            _download_pinned_snapshot(
                source=source,
                weights_map=dict(meta.get("weights_sha256") or {}),
                destination=destination,
            )
        except Exception as exc:
            all_errors.append(f"Weight snapshot download failed for '{repo_name}': {type(exc).__name__}: {exc}")
            continue
        all_errors.extend(verify_repo_and_weights(repo_name, meta, repo_dir))
    return all_errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify Phase 2 pinned packages, commits, licenses, and weights.")
    parser.add_argument("--lock", default=str(Path(__file__).resolve().parent / "phase2_lock.json"))
    parser.add_argument("--check-lock", action="store_true", help="Validate lock manifest syntax & license policy")
    parser.add_argument("--check-install", action="store_true", help="Check commercial installation eligibility before provisioning")
    parser.add_argument("--print-pip-group", default=None, help="Print exact pinned pip specs for a group")
    parser.add_argument("--verify-packages", nargs="*", default=None, help="Verify installed pip versions for groups")
    parser.add_argument("--verify-alchemy-runtime", action="store_true", help="Verify Demucs & BasicPitch ONNX runtime imports")
    parser.add_argument("--verify-repos", default=None, help="Verify already-synced repos and weight SHA-256 digests offline")
    parser.add_argument("--sync-repos", default=None, help="Sync & verify pinned git repos into models_dir")
    args = parser.parse_args(argv)

    lock = load_lock(Path(args.lock))

    if args.check_lock or args.check_install:
        allowed_spdx = set(lock.get("allowed_spdx_licenses") or [])
        for pkg, meta in lock["pinned_packages"].items():
            if not str(meta.get("version", "")).strip():
                print(f"[ERROR] Missing pinned version for package '{pkg}'.", file=sys.stderr)
                return 1
            lic = str(meta.get("spdx_license", "")).strip()
            if allowed_spdx and lic not in allowed_spdx:
                print(f"[ERROR] Package '{pkg}' has disallowed license '{lic}' (allowed: {sorted(allowed_spdx)}).", file=sys.stderr)
                return 1
        for req_tool in ("pip", "setuptools", "wheel"):
            if req_tool not in lock["pinned_packages"]:
                print(f"[ERROR] Build tool '{req_tool}' must be explicitly pinned in phase2_lock.json.", file=sys.stderr)
                return 1
        print(
            f"[CHECK] Phase 2 lock manifest verified ({len(lock['pinned_packages'])} pinned pip packages, "
            f"{len(lock['pinned_repositories'])} green-listed model repos, fail-closed policy active)."
        )
        blockers = installation_blockers(lock)
        for reason in blockers:
            print(f"[INSTALL BLOCKED] {reason}", file=sys.stderr)
        if args.check_install and blockers:
            return 1
        return 0

    if args.print_pip_group:
        print(" ".join(format_pip_specs(lock, args.print_pip_group)))
        return 0

    if args.verify_packages is not None:
        errs = verify_installed_packages(lock, groups=args.verify_packages or None)
        if errs:
            for e in errs:
                print(f"[ERROR] {e}", file=sys.stderr)
            return 1
        print("[OK] All pinned Phase 2 package versions verified.")
        return 0

    if args.verify_alchemy_runtime:
        errs = verify_alchemy_runtime()
        if errs:
            for e in errs:
                print(f"[ERROR] {e}", file=sys.stderr)
            return 1
        print("[OK] Clean commercial Demucs & BasicPitch ONNX runtime verified.")
        return 0

    if args.verify_repos:
        errs = verify_all_repositories(lock, Path(args.verify_repos))
        if errs:
            for e in errs:
                print(f"[ERROR] {e}", file=sys.stderr)
            return 1
        print("[OK] All synced Phase 2 repositories, licenses, and weight SHA-256 digests verified.")
        return 0

    if args.sync_repos:
        errs = sync_and_verify_repositories(lock, Path(args.sync_repos))
        if errs:
            for e in errs:
                print(f"[ERROR] {e}", file=sys.stderr)
            return 1
        print("[OK] All pinned Phase 2 repositories, licenses, and weight SHA-256 digests verified.")
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
