"""Benchmark the full synchronous render response on the 9-channel 6/8 fixture.

Use python -B scripts/benchmark_remix.py --runs 24 --both for both G3 cases.
Each fresh process uses a temporary project store and a cold render before
its distinct hot edits. No precomputed audio, model server, or user project.
The timed HTTP response includes DSP, verification, I/O and publication.
Add --verify-g1 for a same-runner control from the fixed G1 commit, and
--profile-hot for one extra fader request excluded from the measured samples.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
from functools import wraps
import hashlib
from http.client import HTTPConnection
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import platform
import socket
import statistics
import subprocess
import sys
import tarfile
import tempfile
import threading
from time import perf_counter, thread_time

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
import soundfile as sf

from studio_core.audio import mix_math
from studio_core.audio.offline_synth import canonical_pcm16_info, render_blueprint_to_files
from studio_core.audio.remix import remix_source
from studio_core.audio_qa_gate import run_audio_qa_gate
from studio_core.models import WishBlueprint


G1_COMMIT = "273b6ec3a3ffbcf853f665abe277986f0f1fbb1f"
SAMPLE_RATE = 44100
GATES = {"G1_true_peak", "G2_loudness_dynamics", "G3_harmonic_alignment",
         "G4_prosody_and_cliche", "G5_acoustic_clarity"}
WISH_FIXTURE = {
    "wish_text": "餐桌上的手风琴", "form_preset": "sketch_45s",
    "generate_variants": False, "time_sig": "6/8", "genre_pack_id": "indie_folk_ballad",
}


def stable_sha256(value):
    serialized = json.dumps(value, sort_keys=True, ensure_ascii=False,
                            separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def render_evidence(credential, gates):
    # Deliberately exclude project/generation IDs, wall clock, and file paths.
    return {
        "master_wav_sha256": credential["master"]["sha256"],
        "stem_wav_sha256": {name: record["sha256"] for name, record in credential["stems"].items()},
        "five_gates_sha256": stable_sha256(gates),
    }


def runtime():
    cpu_model = platform.processor()
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            label, sep, value = line.partition(":")
            if sep and label.strip() == "model name":
                cpu_model = value.strip()
                break
    except OSError:
        pass
    return {
        "platform": platform.platform(), "architecture": platform.machine(), "cpu_model": cpu_model,
        "python": platform.python_version(), "logical_cpus": os.cpu_count(),
        "available_cpus": len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count(),
        "runner": os.environ.get("ImageOS"), "runner_image": os.environ.get("ImageVersion"),
        "packages": {name: version(name) for name in ("numpy", "scipy", "soundfile", "uvicorn", "pypinyin")},
        "libsndfile": getattr(sf, "__libsndfile_version__", None),
        "pythonhashseed": os.environ.get("PYTHONHASHSEED"), "native_dsp": bool(mix_math._library()),
    }


@contextmanager
def loopback(app):
    """Real Uvicorn and HTTP/1.1. Use an OS-assigned loopback port only."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        address = sock.getsockname()
        config = uvicorn.Config(app, log_level="warning", access_log=False,
                                timeout_keep_alive=120, host=address[0], port=address[1])
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        conn = HTTPConnection(*address, timeout=300)
        try:
            deadline = perf_counter() + 20
            while not server.started:
                if not thread.is_alive() or perf_counter() >= deadline:
                    raise RuntimeError("Local benchmark server failed to start")
                thread.join(.01)

            def request(method, path, payload):
                start = perf_counter()
                conn.request(method, path, json.dumps(payload).encode(), {"Content-Type": "application/json"})
                response = conn.getresponse()
                raw = response.read()
                elapsed = perf_counter() - start
                if response.status != 200:
                    raise RuntimeError(f"{response.status}: {raw[:300]!r}")
                return json.loads(raw), elapsed

            request.base_url = f"http://{address[0]}:{address[1]}"
            yield request
        finally:
            conn.close()
            server.should_exit = True
            thread.join(20)
            if thread.is_alive():
                raise RuntimeError("Benchmark server did not shut down")


@contextmanager
def portable_dsp():
    previous = os.environ.get("MUSEWISH_PORTABLE_DSP")
    os.environ["MUSEWISH_PORTABLE_DSP"] = "1"
    mix_math._library.cache_clear()
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("MUSEWISH_PORTABLE_DSP", None)
        else:
            os.environ["MUSEWISH_PORTABLE_DSP"] = previous
        mix_math._library.cache_clear()


def check_files(render, cred):
    if render["stem_wavs"].keys() != cred["stems"].keys():
        raise RuntimeError("Committed stems do not match the manifest")
    pcm = {}
    for name, filename in {"master": render["master_wav"], **render["stem_wavs"]}.items():
        expected = cred["master"] if name == "master" else cred["stems"][name]
        raw = Path(filename).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected["sha256"]:
            raise RuntimeError("Independent WAV digest mismatch: " + name)
        if canonical_pcm16_info(raw[:44]) != (SAMPLE_RATE, len(raw) - 44):
            raise RuntimeError("Not a complete canonical PCM16 WAV: " + name)
        pcm[name] = hashlib.sha256(memoryview(raw)[44:]).hexdigest()
    return pcm



def profile_one_hot(request, project, project_path):
    """A separate committed diagnostic; never contributes to the saved median."""
    from importlib import import_module
    from unittest.mock import patch
    from studio_core.audio import offline_synth, remix, studio_fx
    from studio_core import audio_qa_gate

    app_module = import_module("backend.app")
    render_helper = getattr(app_module, "_render_and_attach", None)
    render_module = import_module(render_helper.__module__) if render_helper else app_module
    project_store = import_module("backend.project_store")
    changed, _ = request("PATCH", project_path + "/tracks/chords", {"gain_db": -14.25})
    previous = changed["project"]
    spans = {}
    accepted = []
    lock = threading.Lock()
    targets = (
        (remix, "_verify_inputs", "verify_source_dry_and_stems"),
        (remix.DryCache, "hot_master", "hot_master"),
        (remix, "sum_channels", "mix_bus"),
        (offline_synth, "normalize_and_limit_master", "normalize_limit"),
        (offline_synth, "true_peak_4x", "limiter_true_peak"),
        (audio_qa_gate, "true_peak_4x", "qa_true_peak"),
        (audio_qa_gate, "evaluate_g2_loudness_dynamics", "qa_loudness"),
        (audio_qa_gate, "evaluate_g5", "qa_g5"),
        (audio_qa_gate, "measure_vocal_clarity", "vocal_clarity"),
        (studio_fx, "glue", "glue"),
        (remix, "write_session_file", "fsync_and_write_hot_wav"),
        (render_module, "build_render_credential", "readback_sha256"),
        (render_module, "run_audio_qa_gate", "qa_all_five"),
        (project_store.ProjectStore, "commit_artifacts", "commit_artifacts"),
    )
    epoch = perf_counter()

    def wrap(fn, label):
        @wraps(fn)
        def timed(*args, **kwargs):
            start, cpu = perf_counter(), thread_time()
            try:
                result = fn(*args, **kwargs)
                if label == "hot_master":
                    with lock:
                        accepted.append(bool(result is not None and result.accepted))
                return result
            finally:
                span = (start - epoch, perf_counter() - epoch, thread_time() - cpu)
                with lock:
                    spans.setdefault(label, []).append(span)
        return timed

    with ExitStack() as stack:
        for module, name, label in targets:
            if hasattr(module, name):
                stack.enter_context(patch.object(module, name, wrap(getattr(module, name), label)))
        data, elapsed = request("POST", project_path + "/render", {"sample_rate": SAMPLE_RATE, "run_qa": True})
    render = data["render_result"]
    if (not render["remixed"] or not data["qa_report"]["passed"]
            or data["project"]["revision"] != previous["revision"] + 1):
        raise RuntimeError("Invalid profile render; expected a new hot committed revision")
    print("MUSEWISH_G3_DIAGNOSTIC " + json.dumps({
        "http_ms": round(elapsed * 1000, 3), "dsp_qa_ms": round(render["dsp_qa_seconds"] * 1000, 3),
        "speculative_mix_accepted": accepted == [True],
        "note": "Wall spans overlap; thread CPU excludes child thread work",
    }, sort_keys=True), flush=True)
    for label, rows in sorted(spans.items()):
        print("MUSEWISH_G3_SPAN " + json.dumps({
            "stage": label, "calls": len(rows),
            "first_ms": round(min(start for start, _, _ in rows) * 1000, 3),
            "last_ms": round(max(end for _, end, _ in rows) * 1000, 3),
            "max_wall_ms": round(max(end - start for start, end, _ in rows) * 1000, 3),
            "thread_cpu_ms": round(sum(cpu for _, _, cpu in rows) * 1000, 3),
        }, sort_keys=True), flush=True)


def benchmark(store, count, automation=False, profile=False):
    # Import after the caller has set an isolated data root; backend.app
    # also creates its module-level ASGI app on import.
    from backend.app import create_app

    app = create_app(projects_dir=store, local_gpu_url="http://127.0.0.1:19999")
    mode = "volume_pan" if automation else "fader"
    env = runtime()
    np.show_runtime()
    with loopback(app) as request:
        initial, _ = request("POST", "/api/wish", WISH_FIXTURE)
        project = initial["project"]
        bp = project["blueprint"]
        identity = (len(bp["tracks_mix"]), bp["duration_seconds"], bp["time_sig"])
        if identity != (9, 54.68, "6/8"):
            raise RuntimeError(f"Benchmark fixture changed: {identity}")
        path = "/api/projects/" + project["project_id"]
        print(f"HTTP/1.1 loopback: {mode}, tracks/duration/meter={identity}, {SAMPLE_RATE} Hz, "
              f"native DSP={env['native_dsp']}")
        print("Warm-up: one cold committed render; edit time separate. Time ends at the final response byte.")
        intervals, totals, dsp_qa, observed = [], [], [], []
        for i in range(count + 1):
            edit = 0.
            gain = None
            if i:
                # Distinct gains, including the two values from the original baseline.
                gain = [-11., -12., -9.][i-1] if i <= 3 else round(-5.1 - .07 * i, 3)
                if automation:
                    lanes = bp["automation_lanes"]
                    lanes["chords"].update(volume=[dict(beat=0,value=.85),dict(beat=72,value=1-i*.004)],
                                            pan=[dict(beat=0,value=-.25),dict(beat=72,value=.25-i*.003)])
                    changed, edit = request("PUT",path+"/blueprint",{"automation_lanes":lanes,
                                                "expected_revision":project["revision"]})
                    gain = "lanes"
                else:
                    changed, edit = request("PATCH", path + "/tracks/chords", {"gain_db": gain})
                project = changed["project"]
            data, elapsed = request("POST", path + "/render", {"sample_rate": SAMPLE_RATE, "run_qa": True})
            render = data["render_result"]
            cred = render["render_credential"]
            gates = data["qa_report"]["gates"]
            peak, loudness = gates["G1_true_peak"], gates["G2_loudness_dynamics"]
            if (bool(render["remixed"]) != bool(i) or not data["qa_report"]["passed"]
                    or gates.keys() != GATES or not all(gate["passed"] for gate in gates.values())
                    or cred["engine_mode"] != "symbolic_whitebox" or cred["sample_rate"] != SAMPLE_RATE
                    or set(cred["stems"]) != {track["name"] for track in bp["tracks_mix"]}
                    or data["project"]["revision"] != project["revision"] + 1):
                raise RuntimeError(f"Invalid render result on trial {i} {gates}")
            project = data["project"]
            evidence = render_evidence(cred, gates)
            if i:
                if any(evidence["master_wav_sha256"] == trial["master_wav_sha256"] for trial in observed):
                    raise RuntimeError(f"Hot edit {i} did not produce a distinct committed master")
                intervals.append(elapsed)
                totals.append(edit + elapsed)
                dsp_qa.append(float(render["dsp_qa_seconds"]))
            else:
                cold_pcm = check_files(render, cred)
                cold_seconds = elapsed
            observed.append(evidence)
            print(f"{i:02d} gain={str(gain):>6} patch={edit:.4f} render={elapsed:.4f} "
                  f"remix={render['remixed']} G1={peak['true_peak_dbtp']} G2={loudness['integrated_lufs']} "
                  f"master_sha256={cred['master']['sha256']}", flush=True)

        # Independent read-back and portable reference outside the timed trials.
        final_pcm = check_files(render, cred)
        current = WishBlueprint.from_dict(project["blueprint"])
        with portable_dsp():
            report = run_audio_qa_gate(current, render["master_wav"],
                                       dry_vocal=Path(render["master_wav"]).parents[1]/cred["dry_generation"]/"dry/vocal.wav")
            if report.gates != gates:
                raise RuntimeError("Portable QA differs from the render response")
            print("Independent hashlib verification (master and 9 stems) and portable G1-G5: OK")
            # No speculative plan. Normal channel processing, NumPy summation,
            # SciPy filters and the same verified dry generation and effects.
            with remix_source(Path(render["master_wav"]).parent, cred):
                reference = render_blueprint_to_files(current, store.parent / "reference", sample_rate=SAMPLE_RATE)
            if not reference["remixed"] or reference["stem_wavs"].keys() != cred["stems"].keys():
                raise RuntimeError("Portable reference did not use the same set of dry stems")
            check_files(reference, cred)
            print("Portable mix SHA-256 against the final HTTP render (master and 9 stems): OK")
        durations = sorted(intervals)
        median_s = statistics.median(durations)
        p95_s = durations[math.ceil(count * .95) - 1]
        evidence = {
            "schema": "musewish/remix-benchmark/1", "comparison_target_g1": G1_COMMIT,
            "role": os.environ.get("MUSEWISH_G3_BENCHMARK_ROLE", "standalone"),
            "fixture": {"wish": WISH_FIXTURE, "track_count": identity[0], "duration_s": identity[1],
                        "meter": identity[2], "sample_rate": SAMPLE_RATE, "mode": mode},
            "runtime": env, "warmup_cold_renders": 1, "cold_seconds": round(cold_seconds, 6),
            "cold": {**observed[0], "pcm16_sha256": cold_pcm},
            "final": {**observed[-1], "pcm16_sha256": final_pcm},
            "all_trials_sha256": stable_sha256(observed), "hot_runs": count,
            "master_sequence_sha256": stable_sha256([trial["master_wav_sha256"] for trial in observed]),
            "stem_sequences_sha256": {name: stable_sha256([trial["stem_wav_sha256"][name] for trial in observed])
                                       for name in observed[0]["stem_wav_sha256"]},
            "acoustic_sequence_sha256": stable_sha256([trial["five_gates_sha256"] for trial in observed]),
            "median_ms": round(median_s * 1000, 3), "p95_ms": round(p95_s * 1000, 3),
            "min_ms": round(durations[0] * 1000, 3), "max_ms": round(durations[-1] * 1000, 3),
            "under_180ms": sum(x < .180 for x in intervals), "under_500ms": sum(x < .5 for x in intervals),
            "median_below_180ms": median_s < .180,
            "edit_plus_render_median_ms": round(statistics.median(totals) * 1000, 3),
            "dsp_qa_median_ms": round(statistics.median(dsp_qa) * 1000, 3),
            "hot_render_ms": [round(x * 1000, 3) for x in intervals],
        }
        print(f"n={count}, median={evidence['median_ms']:.3f} ms, p95={evidence['p95_ms']:.3f} ms, "
              f"max={evidence['max_ms']:.3f} ms, 500 ms target={evidence['under_500ms']}/{count}")
        print("MUSEWISH_G3_EVIDENCE " + json.dumps(evidence, sort_keys=True, ensure_ascii=False), flush=True)
        if profile:
            profile_one_hot(request, project, path)
        return evidence


# Both executions use this same harness. Only application sources differ.
G1_FIELDS = ("fixture", "warmup_cold_renders", "hot_runs", "cold", "final", "all_trials_sha256",
             "master_sequence_sha256", "stem_sequences_sha256", "acoustic_sequence_sha256")
G1_REPO = "KatouAkane/muse-wish-studio-dot"
REPO_ROOT = Path(__file__).resolve().parents[1]


def git_control(*arguments):
    return subprocess.run(
        ["git", "-C", str(REPO_ROOT), *arguments], shell=False,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace", timeout=120,
    )


@contextmanager
def pinned_g1_harness():
    """Archive only the fixed G1 object; the paired control uses identical timing code."""
    commit = G1_COMMIT + "^{commit}"
    if git_control("cat-file", "-e", commit).returncode != 0:
        checkout = os.environ.get("GITHUB_WORKSPACE", "")
        branch = os.environ.get("GITHUB_HEAD_REF") or os.environ.get("GITHUB_REF_NAME")
        if (os.environ.get("GITHUB_ACTIONS") != "true"
                or not checkout or Path(checkout).resolve() != REPO_ROOT
                or branch != "dot/g3-muse-m0"
                or os.environ.get("GITHUB_REPOSITORY", "").casefold() != G1_REPO.casefold()
                or os.environ.get("GITHUB_SERVER_URL") != "https://github.com"
                or os.environ.get("GITHUB_WORKFLOW") != "Dot Gate (muse-wish-studio)"):
            raise RuntimeError(f"Pinned G1 {G1_COMMIT} is unavailable in the local checkout; offline parity unverified")
        origin = git_control("remote", "get-url", "--all", "origin")
        allowed = {f"https://github.com/{G1_REPO}{suffix}".casefold() for suffix in ("", ".git")}
        urls = origin.stdout.splitlines()
        if origin.returncode != 0 or len(urls) != 1 or urls[0].casefold() not in allowed:
            raise RuntimeError("Pinned G1 fetch refused: the Actions checkout origin is not the authorized shadow repo")
        result = git_control("fetch", "--no-tags", "--depth=1", "--no-recurse-submodules",
                             "--no-write-fetch-head", "origin", G1_COMMIT)
        if result.returncode != 0:
            # Git remote diagnostics can contain authentication details.
            raise RuntimeError("Pinned G1 fetch failed using the existing Actions checkout authorization")
    actual = git_control("rev-parse", "--verify", commit)
    if actual.returncode != 0 or actual.stdout.strip() != G1_COMMIT:
        raise RuntimeError("Resolved G1 commit does not match the immutable reference")
    with tempfile.TemporaryDirectory(prefix="mw_g1_control_") as temp:
        root = Path(temp)
        archive = root / "source.tar"
        source = root / "source"
        source.mkdir()
        if git_control("archive", "--format=tar", f"--output={archive}", G1_COMMIT).returncode != 0:
            raise RuntimeError("Cannot archive the pinned offline G1 source")
        with tarfile.open(archive, mode="r:") as files:
            members = files.getmembers()
            if any(not (member.isfile() or member.isdir()) for member in members):
                raise RuntimeError("Pinned G1 benchmark archive contains a non-regular path")
            files.extractall(source, members=members, filter="data")
        harness = source / "scripts" / Path(__file__).name
        harness.write_bytes(Path(__file__).read_bytes())
        yield harness


def run_case(harness, count, automation, role, profile):
    mode = "volume_pan" if automation else "fader"
    print(f"Paired benchmark: {role}, {mode}, {count} timed hot renders", flush=True)
    command = [sys.executable, "-B", str(harness), "--runs", str(count)]
    if automation:
        command.append("--automation")
    if profile:
        command.append("--profile-hot")
    env = {**os.environ, "PYTHONHASHSEED": "42", "PYTHONIOENCODING": "utf-8", "MUSEWISH_G3_BENCHMARK_ROLE": role}
    seen = []
    with subprocess.Popen(command, shell=False, env=env, text=True, encoding="utf-8",
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as child:
        for line in child.stdout:
            print(line, end="", flush=True)
            if line.startswith("MUSEWISH_G3_EVIDENCE "):
                seen.append(json.loads(line.removeprefix("MUSEWISH_G3_EVIDENCE ")))
        if child.wait():
            raise RuntimeError(f"Benchmark process failed for {role}/{mode}")
    if len(seen) != 1 or seen[0]["fixture"]["mode"] != mode or seen[0]["hot_runs"] != count:
        raise RuntimeError(f"Incomplete benchmark evidence for {role}/{mode}")
    return seen[0]


def verify_paired_g1(controls, candidate):
    mode = candidate["fixture"]["mode"]
    control_rt = {k: v for k, v in controls["runtime"].items() if k != "native_dsp"}
    candidate_rt = {k: v for k, v in candidate["runtime"].items() if k != "native_dsp"}
    if (controls["comparison_target_g1"] != G1_COMMIT or candidate["comparison_target_g1"] != G1_COMMIT
            or controls["role"] != "pinned_g1" or candidate["role"] != "candidate"
            or control_rt != candidate_rt):
        raise RuntimeError(f"Invalid same-runner G1 execution identity in {mode}")
    mismatches = [field for field in G1_FIELDS if controls[field] != candidate[field]]
    if mismatches:
        differing_stems = sorted(name for name, digest in controls["stem_sequences_sha256"].items()
                                 if candidate["stem_sequences_sha256"].get(name) != digest)
        raise RuntimeError(f"Exact same-runner G1 parity failed for {mode}: {', '.join(mismatches)}; "
                           f"differing stem sequences={differing_stems}")
    print(f"MUSEWISH_G3_G1_PARITY {mode}: 25 committed renders (master + nine stem WAVs), PCM16 endpoints "
          f"and all five gates match {G1_COMMIT}; trial chain={candidate['all_trials_sha256']}", flush=True)
    print("MUSEWISH_G3_COMPARISON " + json.dumps({
        "mode": mode, "control_median_ms": controls["median_ms"], "candidate_median_ms": candidate["median_ms"],
        "control_p95_ms": controls["p95_ms"], "candidate_p95_ms": candidate["p95_ms"],
        "candidate_24_under_500ms": candidate["under_500ms"],
        "candidate_median_below_180ms": candidate["median_below_180ms"],
    }, sort_keys=True), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=12)
    parser.add_argument("--verify-g1", action="store_true", help="Run the fixed G1 control on this runner and require exact parity")
    parser.add_argument("--profile-hot", action="store_true", help="Profile one additional full fader remix outside all timed trials")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--automation", action="store_true", help="Edit volume and pan curves together")
    modes.add_argument("--both", action="store_true", help="Run both cases in independent fresh processes")
    args = parser.parse_args()
    if not 1 <= args.runs <= 48:
        parser.error("runs must be in 1..48")
    if args.verify_g1 and args.runs != 24:
        parser.error("--verify-g1 requires --runs 24")
    if args.profile_hot and args.automation:
        parser.error("--profile-hot is available for the fader case")
    if args.verify_g1:
        with pinned_g1_harness() as original:
            for automation in ((False, True) if args.both else (args.automation,)):
                profile = args.profile_hot and not automation
                reference = run_case(original, args.runs, automation, "pinned_g1", profile)
                candidate = run_case(Path(__file__).resolve(), args.runs, automation, "candidate", profile)
                verify_paired_g1(reference, candidate)
    elif args.both:
        for automation in (False, True):
            run_case(Path(__file__).resolve(), args.runs, automation, "standalone", args.profile_hot and not automation)
    else:
        with tempfile.TemporaryDirectory(prefix="mw_remix_bench_") as temp:
            root = Path(temp)
            store = root / "data" / "projects"
            os.environ.update(MUSEWISH_DATA_ROOT=str(store.parent), MUSEWISH_PROJECTS_DIR=str(store),
                              MUSEWISH_CONTROL_DIR=str(root / "control"))
            benchmark(store, args.runs, args.automation, profile=args.profile_hot)
