"""Bounded G6 preflight for the real local punch and pitch-tune endpoints.

Run each mode in a fresh interpreter. This is not the 24-response G6 acceptance
trial, and it never gets called by the ordinary push/PR gate.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
from http.client import HTTPConnection
import io
import json
import math
import os
from pathlib import Path
import re
import socket
import statistics
import tempfile
from threading import Thread
from time import perf_counter
from urllib.parse import urlencode

import numpy as np
import soundfile as sf
import uvicorn

from benchmark_remix import GATES, SAMPLE_RATE, WISH_FIXTURE, portable_dsp, runtime, stable_sha256
from studio_core.audio import live_recorder as live
from studio_core.audio.offline_synth import canonical_pcm16_info
from studio_core.audio_qa_gate import run_audio_qa_gate
from studio_core.models import WishBlueprint, compute_blueprint_hash
from studio_core.safe_fs import directory_session, open_session_file


G3 = "70f01c1a884e394350507ec8b4e9b57b7815ef1e"
FIXTURE = (9, 54.68, "6/8", 44100)
TARGET_SECONDS = 0.380
GENERATION = re.compile(r"gen_[0-9]{8}_[0-9]{6}_[a-f0-9]{8}")
PROJECT = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}")
TRACK = re.compile(r"[a-zA-Z0-9_-]{1,64}")
DIGEST = re.compile(r"[a-f0-9]{64}")


class PreflightError(RuntimeError):
    """A fixed safe public witness failure label."""


def require(condition, label):
    if not condition:
        raise PreflightError(label)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def isolate(root):
    home = root / "home"
    home.mkdir()
    projects = root / "data" / "projects"
    os.environ.update(HOME=str(home), USERPROFILE=str(home),
        MUSEWISH_DATA_ROOT=str(projects.parent), MUSEWISH_PROJECTS_DIR=str(projects),
        MUSEWISH_CONTROL_DIR=str(root / "control"),
        MUSEWISH_LOCAL_GPU_URL="http://127.0.0.1:19999")
    for key in ("MUSEWISH_REMOTE_GPU_URL", "MUSEWISH_WORKER_TOKEN",
                "OPENAI_BASE_URL", "OPENAI_API_KEY", "OPENAI_MODEL",
                "MUSEWISH_EXPECT_ROOT", "MUSEWISH_EXPECT_PROJECTS_DIR"):
        os.environ.pop(key, None)
    return projects


@contextmanager
def loopback(app):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        address = sock.getsockname()
        server = uvicorn.Server(uvicorn.Config(
            app, host=address[0], port=address[1], log_level="critical", access_log=False,
            timeout_keep_alive=120,
        ))
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        connection = HTTPConnection(*address, timeout=180)
        try:
            deadline = perf_counter() + 20
            while not server.started:
                require(thread.is_alive() and perf_counter() < deadline, "loopback startup failed")
                thread.join(.01)

            def request(method, route, payload=None, *, wav=None):
                if wav is not None:
                    body, mime = wav, "audio/wav"
                elif payload is not None:
                    body, mime = json.dumps(payload, allow_nan=False).encode(), "application/json"
                else:
                    body, mime = None, "application/json"
                t0 = perf_counter()
                connection.request(method, route, body, {"Content-Type": mime})
                response = connection.getresponse()
                raw = response.read((16 << 20) + 1)
                seconds = perf_counter() - t0
                # Do not echo error snippets, paths, payload, or result text.
                require(response.status == 200 and len(raw) <= 16 << 20,
                        f"local HTTP {method} failed: status={response.status}")
                return json.loads(raw), seconds

            yield request
        finally:
            connection.close()
            server.should_exit = True
            thread.join(20)
            require(not thread.is_alive(), "loopback shutdown failed")


def checked_file(directory, relative, limit):
    with open_session_file(directory, relative, max_bytes=limit) as stream:
        result = stream.read(limit + 1)
    require(0 < len(result) <= limit, "invalid bounded file")
    return result


def read_evidence(store, project, qa, names):
    """Read physical files independently of receipts and keep only digest metadata."""
    pid = project["project_id"]
    cred = project["render_manifests"]["audio"]
    generation = cred["generation_id"]
    owner = cred.get("dry_generation") or generation
    require(PROJECT.fullmatch(pid) and GENERATION.fullmatch(generation) and GENERATION.fullmatch(owner)
            and cred["generation_dir"] == "audio/" + generation
            and cred["engine_mode"] == "symbolic_whitebox" and cred["sample_rate"] == SAMPLE_RATE
            and cred["committed_revision"] == project["revision"]
            and cred["active_variant"] == project["active_variant"]
            and cred["blueprint_hash"] == compute_blueprint_hash(WishBlueprint.from_dict(project["blueprint"]))
            and set(cred["stems"]) == names, "scope or revision did not commit")
    gates = qa["gates"]
    require(set(gates) == GATES and bool(qa["passed"]) == all(v["passed"] for v in gates.values()),
            "five-gate evidence is missing or inconsistent")
    wet, pcm = {}, {}
    with directory_session(store) as root, root.directory((pid, "audio")) as audio:
        with audio.directory((generation,)) as current:
            for track in ("master", *sorted(names)):
                relative = "master.wav" if track == "master" else "stems/" + track + ".wav"
                record = cred["master"] if track == "master" else cred["stems"][track]
                raw = checked_file(current, relative, 32 << 20)
                wet[track] = sha(raw)
                require(wet[track] == record["sha256"] and canonical_pcm16_info(raw[:44])
                        == (SAMPLE_RATE, len(raw) - 44), "physical master or stem evidence disagrees")
                pcm[track] = sha(memoryview(raw)[44:])
        with audio.directory((owner, "dry")) as index_dir:
            index_raw = checked_file(index_dir, "index.json", 1 << 20)
        require(sha(index_raw) == cred["dry_digest"], "physical dry index evidence disagrees")
        index = json.loads(index_raw)
        files = index["files"]
        require(set(files) == names and all(DIGEST.fullmatch(v) for v in files.values()),
                "dry manifest track set is incomplete")
        owners = index.get("track_owners")
        if owners is not None:
            require(isinstance(owners, dict) and set(owners) == names
                    and all(GENERATION.fullmatch(item) for item in owners.values()), "dry owner map is invalid")
        vocal_owner = owners["vocal"] if owners is not None else owner
        with audio.directory((vocal_owner, "dry")) as leaf:
            raw = checked_file(leaf, "vocal.wav", 40 << 20)
        require(sha(raw) == files["vocal"], "physical affected dry vocal evidence disagrees")
    with sf.SoundFile(io.BytesIO(raw)) as stream:
        require(stream.samplerate == SAMPLE_RATE and stream.channels == 2 and stream.subtype == "FLOAT",
                "affected dry vocal format disagrees")
        voice = stream.read(dtype="float32", always_2d=True)
    require(np.isfinite(voice).all() and len(voice) > SAMPLE_RATE * 54, "affected dry vocal does not match load")
    return {
        "wet_wav_sha256": wet, "wet_pcm16_sha256": pcm, "dry_vocal_wav_sha256": files["vocal"],
        "dry_vocal_float32_sha256": sha(np.asarray(voice, dtype="<f4").tobytes()),
        "dry_manifest_hashes": dict(files), "five_gates_sha256": stable_sha256(gates),
        "five_gates_passed": bool(qa["passed"]),
    }, voice


def benchmark(mode, count, store):
    from backend.app import create_app

    app = create_app(projects_dir=store, local_gpu_url="http://127.0.0.1:19999")
    with loopback(app) as request:
        created, _ = request("POST", "/api/wish", {**WISH_FIXTURE, "use_byok_playwright": False})
        initial = created["project"]
        bp = WishBlueprint.from_dict(initial["blueprint"])
        names = {t.name for t in bp.tracks_mix}
        fixture = (len(names), initial["blueprint"]["duration_seconds"], bp.time_sig, SAMPLE_RATE)
        require(fixture == FIXTURE and all(TRACK.fullmatch(n) for n in names), "preflight fixture changed")
        path = "/api/projects/" + initial["project_id"]
        baseline, cold_seconds = request("POST", path + "/render",
            {"engine_mode":"symbolic_whitebox", "sample_rate":SAMPLE_RATE, "run_qa":True,
             "prefer_edge_tts":False})
        project = baseline["project"]
        cold, cold_voice = read_evidence(store, project, baseline["qa_report"], names)
        info, _ = request("GET", path + "/vocal-pitch")
        require(info["revision"] == project["revision"], "pitch metadata revision changed")
        unlocked = {section.id for section in bp.sections if not section.locked}
        blob = next((b for b in info["blobs"] if b["section"] in unlocked
                     and 25 <= round(b["center"]) <= 99), None)
        require(blob is not None, "fixture contains no voiced unlocked blob")
        section = blob["section"]
        start, end = live.window(bp, section, SAMPLE_RATE, len(cold_voice))
        original = cold_voice[start:end]
        require(len(original) > SAMPLE_RATE // 2, "affected section outside the fixture")

        durations, observed = [], []
        previous = cold
        for number in range(count + 1):
            # First distinct edit is an unscored primer. Never time a no-op/retry.
            revision = project["revision"]
            if mode == "punch":
                gain = np.float32(.92 + number * .035)
                body = live.wav(np.ascontiguousarray(original * gain), SAMPLE_RATE)
                query = urlencode(dict(revision=revision, track="vocal", section=section, take=0,
                                       offset=0, auto="false", gate=-80))
                outcome, seconds = request("POST", path + "/takes?" + query, wav=body)
            else:
                aim = round(blob["center"]) + (-1 if number % 2 else 1)
                outcome, seconds = request("POST", path + "/vocal-tune",
                    {"revision":revision, "section":section, "blob":blob["id"],
                     "target":aim, "strength":.45 + number * .05})
            project = outcome["project"]
            require(project["revision"] == revision + 1, "edit did not publish exactly once")
            evidence, voice = read_evidence(store, project, outcome["qa_report"], names)
            require(evidence["wet_wav_sha256"]["master"] != previous["wet_wav_sha256"]["master"]
                    and evidence["dry_vocal_wav_sha256"] != previous["dry_vocal_wav_sha256"],
                    "performance edit produced no new audio")
            require(all(evidence["dry_manifest_hashes"][n] == cold["dry_manifest_hashes"][n]
                        for n in names if n != "vocal"), "an unrelated dry track changed")
            previous = evidence
            if number:
                observed.append(evidence)
                durations.append(seconds)
            else:
                primer_ms = round(seconds * 1000, 3)
                primer_sha = stable_sha256(evidence)

        generation = project["render_manifests"]["audio"]["generation_id"]
        master = store / project["project_id"] / "audio" / generation / "master.wav"
        with portable_dsp():
            qa = run_audio_qa_gate(bp, master, sample_rate=SAMPLE_RATE, dry_vocal=voice,
                                  engine_mode="symbolic_whitebox")
        require(stable_sha256(qa.gates) == observed[-1]["five_gates_sha256"],
                "portable final five-gate report disagrees")

    elapsed = sorted(durations)
    numeric = [round(value * 1000, 3) for value in durations]
    return {
        "schema": "musewish/g6-performance-preflight/1", "preflight_only": True, "comparison_base": G3,
        "fixture": {"tracks":fixture[0], "song_seconds":fixture[1], "meter":fixture[2], "sample_rate":fixture[3]},
        "operation":mode, "runtime":runtime(), "cold_render_ms":round(cold_seconds * 1000, 3),
        "unscored_primer_ms":primer_ms, "unscored_primer_sha256":primer_sha, "hot_ms":numeric, "samples":count,
        "median_ms":round(statistics.median(elapsed) * 1000, 3),
        "p95_ms":round(elapsed[math.ceil(count * .95) - 1] * 1000, 3),
        "max_ms":round(elapsed[-1] * 1000, 3), "strict_under_380ms":sum(x < TARGET_SECONDS for x in elapsed),
        "all_five_gates_passed":all(row["five_gates_passed"] for row in [cold, *observed]),
        "baseline_receipt":cold, "evidence_sha256":stable_sha256(observed),
        "master_sequence_sha256":stable_sha256([r["wet_wav_sha256"]["master"] for r in observed]),
        "stem_sequence_sha256":stable_sha256([{k:v for k,v in r["wet_wav_sha256"].items() if k != "master"} for r in observed]),
        "pcm16_sequence_sha256":stable_sha256([r["wet_pcm16_sha256"] for r in observed]),
        "acoustic_sequence_sha256":stable_sha256([r["five_gates_sha256"] for r in observed]),
        "affected_dry_sequence_sha256":stable_sha256([[r["dry_vocal_wav_sha256"],r["dry_vocal_float32_sha256"]] for r in observed]),
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--mode", required=True, choices=("punch","vocal-tune"))
    cli.add_argument("--runs", type=int, default=2, choices=(1,2,3))
    args = cli.parse_args()
    try:
        with tempfile.TemporaryDirectory(prefix="muse-g6-preflight-") as temp:
            result = benchmark(args.mode, args.runs, isolate(Path(temp)))
        print("MUSEWISH_G6_PREFLIGHT " + json.dumps(result, sort_keys=True, allow_nan=False), flush=True)
    except PreflightError as failure:
        print("MUSEWISH_G6_PREFLIGHT_ERROR " + json.dumps({"operation":args.mode, "check":str(failure)}), flush=True)
        return 1
    except Exception as failure:
        print("MUSEWISH_G6_PREFLIGHT_ERROR " + json.dumps({"operation":args.mode, "type":type(failure).__name__}), flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
