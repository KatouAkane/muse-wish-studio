"""Benchmark the full synchronous render response on the 9-channel 6/8 fixture.

Use python -B scripts/benchmark_remix.py --runs 24 --both for both G3 cases.
Each fresh process uses a temporary project store and a cold render before
its distinct hot edits. No precomputed audio, model server, or user project.
The timed HTTP response includes DSP, verification, I/O and publication.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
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
import tempfile
import threading
from time import perf_counter

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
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
    return {
        "platform": platform.platform(), "architecture": platform.machine(),
        "python": platform.python_version(), "logical_cpus": os.cpu_count(),
        "available_cpus": len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count(),
        "runner": os.environ.get("ImageOS"), "runner_image": os.environ.get("ImageVersion"),
        "packages": {name: version(name) for name in ("numpy", "scipy", "soundfile", "uvicorn", "pypinyin")},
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


def benchmark(store, count, automation=False):
    # Import after the caller has set an isolated data root; backend.app
    # also creates its module-level ASGI app on import.
    from backend.app import create_app

    app = create_app(projects_dir=store, local_gpu_url="http://127.0.0.1:19999")
    mode = "volume_pan" if automation else "fader"
    env = runtime()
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
        intervals, totals, observed = [], [], []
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
                if evidence["master_wav_sha256"] == observed[-1]["master_wav_sha256"]:
                    raise RuntimeError(f"Hot edit {i} did not change the committed master")
                intervals.append(elapsed)
                totals.append(edit + elapsed)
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
            "fixture": {"wish": WISH_FIXTURE, "track_count": identity[0], "duration_s": identity[1],
                        "meter": identity[2], "sample_rate": SAMPLE_RATE, "mode": mode},
            "runtime": env, "warmup_cold_renders": 1, "cold_seconds": round(cold_seconds, 6),
            "cold": {**observed[0], "pcm16_sha256": cold_pcm},
            "final": {**observed[-1], "pcm16_sha256": final_pcm},
            "all_trials_sha256": stable_sha256(observed), "hot_runs": count,
            "median_ms": round(median_s * 1000, 3), "p95_ms": round(p95_s * 1000, 3),
            "min_ms": round(durations[0] * 1000, 3), "max_ms": round(durations[-1] * 1000, 3),
            "under_180ms": sum(x < .180 for x in intervals), "under_500ms": sum(x < .5 for x in intervals),
            "median_below_180ms": median_s < .180,
            "edit_plus_render_median_ms": round(statistics.median(totals) * 1000, 3),
            "hot_render_ms": [round(x * 1000, 3) for x in intervals],
        }
        print(f"n={count}, median={evidence['median_ms']:.3f} ms, p95={evidence['p95_ms']:.3f} ms, "
              f"max={evidence['max_ms']:.3f} ms, 500 ms target={evidence['under_500ms']}/{count}")
        print("MUSEWISH_G3_EVIDENCE " + json.dumps(evidence, sort_keys=True, ensure_ascii=False), flush=True)
        return evidence


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=12)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--automation", action="store_true", help="Edit volume and pan curves together")
    modes.add_argument("--both", action="store_true", help="Run both cases in independent fresh processes")
    args = parser.parse_args()
    if not 1 <= args.runs <= 48:
        parser.error("runs must be in 1..48")
    if args.both:
        env = {**os.environ, "PYTHONHASHSEED": "42"}
        command = [sys.executable, "-B", str(Path(__file__).resolve()), "--runs", str(args.runs)]
        for flags in ([], ["--automation"]):
            subprocess.run([*command, *flags], env=env, check=True)
    else:
        with tempfile.TemporaryDirectory(prefix="mw_remix_bench_") as temp:
            root = Path(temp)
            store = root / "data" / "projects"
            os.environ.update(MUSEWISH_DATA_ROOT=str(store.parent), MUSEWISH_PROJECTS_DIR=str(store),
                              MUSEWISH_CONTROL_DIR=str(root / "control"))
            benchmark(store, args.runs, args.automation)
