"""Benchmark the full synchronous render response on the 9-channel 6/8 fixture.

Run with python scripts/benchmark_remix.py. Everything lives in a temporary
project store. No precomputed audio, model server, quota, or user project.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
from http.client import HTTPConnection
import json
import math
import os
from pathlib import Path
import socket
import statistics
import sys
import tempfile
import threading
from time import perf_counter

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.app import create_app
from studio_core.audio import mix_math
from studio_core.audio.offline_synth import render_blueprint_to_files
from studio_core.audio.remix import remix_source
from studio_core.audio_qa_gate import run_audio_qa_gate
from studio_core.models import WishBlueprint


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
    for name, filename in {"master": render["master_wav"], **render["stem_wavs"]}.items():
        expected = cred["master"] if name == "master" else cred["stems"][name]
        if hashlib.sha256(Path(filename).read_bytes()).hexdigest() != expected["sha256"]:
            raise RuntimeError("Independent WAV digest mismatch: " + name)


def benchmark(store, count, automation=False):
    app = create_app(projects_dir=store, local_gpu_url="http://127.0.0.1:19999")
    with loopback(app) as request:
        initial, _ = request("POST", "/api/wish", {
            "wish_text": "餐桌上的手风琴", "form_preset": "sketch_45s", "generate_variants": False,
            "time_sig": "6/8", "genre_pack_id": "indie_folk_ballad",
        })
        project = initial["project"]
        bp = project["blueprint"]
        identity = (len(bp["tracks_mix"]), bp["duration_seconds"], bp["time_sig"])
        if identity != (9, 54.68, "6/8"):
            raise RuntimeError(f"Benchmark fixture changed: {identity}")
        path = "/api/projects/" + project["project_id"]
        print(f"HTTP/1.1 loopback, tracks/duration/meter={identity}, 44100 Hz, AVX2={bool(mix_math._library())}")
        print("Separate PATCH time. Render time includes all bytes through end of response.")
        intervals, totals = [], []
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
            data, elapsed = request("POST", path + "/render", {"sample_rate": 44100, "run_qa": True})
            render = data["render_result"]
            cred = render["render_credential"]
            gates = data["qa_report"]["gates"]
            peak, loudness = gates["G1_true_peak"], gates["G2_loudness_dynamics"]
            if (bool(render["remixed"]) != bool(i) or not data["qa_report"]["passed"]
                    or not peak["passed"] or not loudness["passed"] or len(cred["stems"]) != 9
                    or data["project"]["revision"] != project["revision"] + 1):
                raise RuntimeError(f"Invalid render result on trial {i} {gates}")
            project = data["project"]
            if i:
                intervals.append(elapsed)
                totals.append(edit + elapsed)
            print(f"{i:02d} gain={str(gain):>6} patch={edit:.4f} render={elapsed:.4f} "
                  f"remix={render['remixed']} G1={peak['true_peak_dbtp']} G2={loudness['integrated_lufs']} "
                  f"master_sha256={cred['master']['sha256']}", flush=True)

        # Independent read-back and portable reference outside the timed trials.
        check_files(render, cred)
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
                reference = render_blueprint_to_files(current, store.parent / "reference", sample_rate=44100)
            if not reference["remixed"] or reference["stem_wavs"].keys() != cred["stems"].keys():
                raise RuntimeError("Portable reference did not use the same set of dry stems")
            check_files(reference, cred)
            print("Portable mix SHA-256 against the final HTTP render (master and 9 stems): OK")
        print(f"Separate PATCH + render median={statistics.median(totals):.4f}")
        durations = sorted(intervals)
        print(f"n={count} under_500ms={sum(x < .5 for x in intervals)} "
              f"median={statistics.median(durations):.4f} p95={durations[math.ceil(count*.95)-1]:.4f} "
              f"min={min(durations):.4f} max={max(durations):.4f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=12)
    parser.add_argument("--automation",action="store_true",help="Edit volume and pan curves together")
    args = parser.parse_args()
    if not 1 <= args.runs <= 48:
        parser.error("runs must be in 1..48")
    with tempfile.TemporaryDirectory(prefix="mw_remix_bench_") as temp:
        os.environ["MUSEWISH_CONTROL_DIR"] = str(Path(temp) / "control")
        benchmark(Path(temp) / "projects", args.runs, args.automation)
