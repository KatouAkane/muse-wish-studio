"""Same-runner observation of four synthetic v5.0 edit surfaces.

No comparison or promotion. Timed from real loopback POST through all reply
bytes, never from a server timestamp. Only an isolated child serves requests.
"""
from __future__ import annotations

from contextlib import contextmanager
from http.client import HTTPConnection
from importlib import import_module
import hashlib
import json
import math
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, perf_counter_ns
from urllib.parse import urlencode

RATE = 44100
RUNS = 24
PHRASE_GOAL_NS = 180_000_000
BOUND = 16 << 20
SURFACES = ("punch", "vocal-tune")
ROOT = Path(__file__).resolve().parents[1]
HOME_DIRS = {
    "HOME": "home", "USERPROFILE": "home", "APPDATA": "appdata", "LOCALAPPDATA": "localappdata",
    "XDG_CONFIG_HOME": "xdg/config", "XDG_DATA_HOME": "xdg/data", "XDG_CACHE_HOME": "xdg/cache",
    "TMP": "tmp", "TEMP": "tmp", "TMPDIR": "tmp", "MUSEWISH_DATA_ROOT": "data",
    "MUSEWISH_PROJECTS_DIR": "data/projects", "MUSEWISH_CONTROL_DIR": "control",
    "MUSEWISH_MODELS_DIR": "models", "MUSEWISH_GPU_EXCHANGE_DIR": "exchange",
}
PRESERVE = ("PATH", "SystemRoot", "SYSTEMROOT", "WINDIR", "LANG", "LC_ALL", "LC_CTYPE",
            "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "PROCESSOR_IDENTIFIER")
FIXED = {"MUSEWISH_LOCAL_GPU_URL": "http://127.0.0.1:1", "MUSEWISH_PORTABLE_DSP": "1",
         "OPENBLAS_NUM_THREADS": "2", "OMP_NUM_THREADS": "2", "MKL_NUM_THREADS": "2"}


class EvidenceError(RuntimeError):
    pass


def require(value, message):
    if not value:
        raise EvidenceError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode()


def validate_positive_samples(rows):
    require(len(rows) == RUNS and all(type(x) is int and x > 0 for x in rows), "invalid timed sample set")
    return sorted(rows)


def summarize(rows, phrase):
    s = validate_positive_samples(rows)
    med = s[RUNS//2 - 1] + s[RUNS//2]
    p95 = s[(95*RUNS + 99)//100 - 1]
    result = {"samples": RUNS, "median_ns_x2": med, "p95_ns": p95,
              "median_ms": round(med/2e6, 3), "p95_ms": round(p95/1e6, 3),
              "elapsed_ns": rows}
    if phrase:
        result.update(target_ms=180, strictly_under_target=sum(x<PHRASE_GOAL_NS for x in rows),
                      median_under_target=med < 2*PHRASE_GOAL_NS)
    return result


def gate_values(qa, names):
    gates = qa["gates"]
    require(set(gates)==names and all(type(gates[name]["passed"]) is bool for name in names),
            "invalid gate outcome fields")
    return {name: gates[name]["passed"] for name in sorted(names)}


def g5_values(qa):
    row = qa["gates"]["G5_acoustic_clarity"]
    keys = ("pitch_error_cents", "clarity_db", "peak_delta", "high_frequency_ratio")
    values = {key: row[key] for key in keys}
    require(type(row["passed"]) is bool and all(v is None or type(v) in (int, float) and math.isfinite(v)
                                               for v in values.values()), "invalid synthetic G5 evidence")
    return dict(passed=row["passed"], **values)


def fresh_environment(root):
    env = {key: os.environ[key] for key in PRESERVE if key in os.environ}
    for _, directory in HOME_DIRS.items():
        (root/directory).mkdir(parents=True, exist_ok=True)
    env.update({key: str(root/directory) for key, directory in HOME_DIRS.items()})
    env.update(FIXED)
    return env


def check_isolation(root):
    require(sys.flags.isolated and sys.flags.no_user_site and sys.flags.dont_write_bytecode
            and not root.is_relative_to(ROOT), "worker is not isolated")
    available = set(PRESERVE) | set(HOME_DIRS) | set(FIXED)
    require(set(map(str.upper, os.environ)) <= {k.upper() for k in available}, "unexpected inherited environment")
    for name, directory in HOME_DIRS.items():
        path = root/directory
        require(os.environ.get(name)==str(path) and path.is_dir() and path.resolve()==path,
                "worker path is not pinned")
    require(all(os.environ.get(k)==v for k, v in FIXED.items()) and
            not any((root/"data/projects").iterdir()) and not any((root/"control").iterdir()),
            "worker project state was not empty")


@contextmanager
def loopback(app, uvicorn, peer):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        peer[:] = [sock.getsockname()]
        server = uvicorn.Server(uvicorn.Config(app, log_level="critical", access_log=False,
                                               timeout_keep_alive=120))
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        connection = HTTPConnection(*peer[0], timeout=120)
        try:
            deadline = monotonic() + 20
            while not server.started:
                require(thread.is_alive() and monotonic()<deadline, "local service startup timeout")
                thread.join(.01)

            def request(method, path, body=None, mime="application/json", binary=False):
                started = perf_counter_ns()
                connection.request(method, path, body=body, headers={"Content-Type": mime})
                res = connection.getresponse()
                raw = res.read(BOUND + 1)
                elapsed = perf_counter_ns() - started
                operation = path.split("?", 1)[0].rsplit("/", 1)[-1]
                require(res.status==200 and 0<len(raw)<=BOUND,
                        "local synthetic " + operation + " response HTTP " + str(res.status))
                return (raw if binary else json.loads(raw)), res.headers, elapsed

            yield request
        finally:
            connection.close()
            server.should_exit = True
            thread.join(20)
            require(not thread.is_alive(), "local service shutdown timeout")


def phrase_window(words, section, blob, begin, end):
    i = blob["id"]
    require(type(i) is int and 0<=i<len(words) and words[i]["section"]==section
            and type(words[i]["line"]) is int, "invalid authored phrase anchor")
    line = words[i]["line"]
    members = [w for w in words if w["section"]==section and w["line"]==line]
    lo = max(begin, round(min(w["start_ms"] for w in members)*RATE/1000))
    hi = min(end, round(max(w["end_ms"] for w in members)*RATE/1000))
    require(0 < hi-lo <= 12*RATE, "fixture phrase is not a bounded authored line")
    return lo, hi


def payload(mode, n, rev, section, blob, original, live, np, preview=False):
    if mode == "punch":
        raw = live.wav(np.ascontiguousarray(original * np.float32(.92+.005*n)), RATE)
        args = dict(revision=rev, section=section, track="vocal", take=0, offset=0, auto="false", gate=-80)
        if preview:
            args["anchor"] = blob["id"]
        route = "/takes" + ("-preview" if preview else "") + "?" + urlencode(args)
        return route, raw, "audio/wav"
    target = round(blob["center"]) + (-1 if n % 2 else 1)
    data = canonical(dict(revision=rev, section=section, blob=blob["id"], target=target, strength=.45+.02*n))
    return "/vocal-tune" + ("-preview" if preview else ""), data, "application/json"


def evidence_source(root):
    check_isolation(root)
    sys.path.insert(0, str(ROOT))
    from scripts import _performance_edit_witness as witness

    peer = []
    witness.network_guard(peer)
    import numpy as np
    import soundfile as sf
    import uvicorn
    mounted = import_module("backend.app")
    from backend._project_transactions import read_project
    from studio_core.audio import live_recorder as live, mix_math
    from studio_core.audio.offline_synth import canonical_pcm16_info, encode_stereo_wav
    from studio_core.export.storyboard_grid import storyboard
    from studio_core.models import WishBlueprint, compute_blueprint_hash
    from studio_core.safe_fs import directory_session, open_session_file

    bindings = dict(np=np, sf=sf, mix_math=mix_math, read_project=read_project,
                    WishBlueprint=WishBlueprint, compute_blueprint_hash=compute_blueprint_hash,
                    canonical_pcm16_info=canonical_pcm16_info, directory_session=directory_session,
                    open_session_file=open_session_file)
    for name, value in bindings.items():
        setattr(witness, name, value)
    app = mounted.app
    store = app.state.store
    require(Path(mounted.__file__).resolve().is_relative_to(ROOT) and
            Path(live.__file__).resolve().is_relative_to(ROOT) and
            Path(witness.__file__).resolve().is_relative_to(ROOT) and
            store.projects_dir.resolve()==root/"data/projects", "fixture import or project directory not pinned")
    return app, witness, store, uvicorn, peer, live, np, storyboard, encode_stereo_wav


def work(mode, root):
    app, w, store, uvicorn, peer, live, np, storyboard, encode = evidence_source(root)
    with loopback(app, uvicorn, peer) as request:
        created, _, _ = request("POST", "/api/wish", canonical(w.WISH_FIXTURE))
        first = created["project"]
        bp = w.WishBlueprint.from_dict(first["blueprint"])
        names = {t.name for t in bp.tracks_mix}
        require((len(names), bp.duration_seconds(), bp.time_sig, RATE)==w.FIXTURE
                and "vocal" in names, "synthetic cold-load fixture changed")
        path = "/api/projects/" + first["project_id"]
        rendered, _, _ = request("POST", path+"/render", canonical(dict(
            engine_mode="symbolic_whitebox", sample_rate=RATE, run_qa=True, prefer_edge_tts=False)))
        project = rendered["project"]
        cold, voice = w.read_evidence(store, project, rendered["qa_report"], names)
        before = project["render_manifests"]["audio"]
        revision = project["revision"]
        pitch, _, _ = request("GET", path+"/vocal-pitch")
        require(pitch["revision"]==revision, "pitch analysis is stale")
        unlocked = {s.id for s in bp.sections if not s.locked}
        blob = next((b for b in pitch["blobs"] if b["section"] in unlocked and
                     type(b.get("line")) is int and 25<=round(b["center"])<=99), None)
        require(blob is not None, "no eligible authored phrase in the fixture")
        section = blob["section"]
        start, end = live.window(bp, section, RATE, len(voice))
        original = voice[start:end].copy()
        require(RATE//2 < len(original) <= 30*RATE, "fixture recording section not bounded")
        lo, hi = phrase_window(storyboard(bp)["words"], section, blob, start, end)
        previews, commits, rows = [], [], []
        last = warmup = None

        # Separate response surface from transaction. No writes during the whole audition series.
        for n in range(RUNS+1):
            route, body, mime = payload(mode, n, revision, section, blob, original, live, np, True)
            raw, headers, elapsed = request("POST", path+route, body, mime, binary=True)
            require(headers.get("Content-Type")=="audio/wav" and headers.get("Cache-Control")=="no-store"
                    and headers.get("X-Revision")==str(revision)
                    and headers.get("X-Start-Frame")==str(lo) and headers.get("X-End-Frame")==str(hi)
                    and w.canonical_pcm16_info(raw[:44])==(RATE, 4*(hi-lo))
                    and len(raw)==44+4*(hi-lo), "preview response did not match pinned phrase")
            current = store.load_project(project["project_id"])
            require(current.revision==revision and current.render_manifests["audio"]==before
                    and current.qa_report.get("gates")==rendered["qa_report"]["gates"],
                    "read-only preview changed the project")
            if n:
                previews.append(elapsed)
            if n==RUNS:
                last = raw

        # Use the unscored transaction primer to prove that the *last* measured
        # audition and the real commit produce exactly the same dry PCM16 window.
        # Both start from the same immutable opening revision and use ordinal 24.
        require(last is not None, "missing canonical audition evidence")
        previous = cold
        for ordinal in range(RUNS+1):
            n = ordinal or RUNS
            revision = project["revision"]
            route, body, mime = payload(mode, n, revision, section, blob, original, live, np)
            reply, _, elapsed = request("POST", path+route, body, mime)
            updated = reply["project"]
            require(updated["revision"]==revision+1 and
                    updated["render_manifests"]["audio"]["generation_id"] != project["render_manifests"]["audio"]["generation_id"],
                    "whole-song transaction did not publish exactly once")
            physical, samples = w.read_evidence(store, updated, reply["qa_report"], names, previous=previous)
            require(physical["wet_pcm16_sha256"]["master"] != previous["wet_pcm16_sha256"]["master"]
                    and physical["dry_vocal_float32_sha256"] != previous["dry_vocal_float32_sha256"]
                    and all(physical["dry_manifest_hashes"][k]==cold["dry_manifest_hashes"][k]
                            for k in names-{"vocal"}), "whole-song edit did not affect exactly the expected dry input")
            qa = reply["qa_report"]
            row = dict(ordinal=ordinal, payload_ordinal=n, wet_wav=physical["wet_wav_sha256"],
                       wet_pcm16=physical["wet_pcm16_sha256"], dry_pcm=physical["dry_vocal_float32_sha256"],
                       five_gates=physical["five_gates_sha256"], five_gates_passed=physical["five_gates_passed"],
                       gates=gate_values(qa, w.GATES), g5=g5_values(qa))
            if ordinal:
                commits.append(elapsed)
                rows.append(row)
            else:
                require(encode(samples[lo:hi], RATE)==last, "last audition differs from real primer commit")
                warmup = row
            project, previous = updated, physical
        return dict(phrase=summarize(previews, True), transaction=summarize(commits, False),
                    last_preview_matches_primer=True, last_preview_sha256=sha(last), phrase_frames=hi-lo,
                    g5_cold=g5_values(rendered["qa_report"]), transaction_warmup=warmup,
                    completed_edits=rows, runtime=w.runtime())


def main():
    if len(sys.argv)==3 and sys.argv[1]=="--synthetic-worker" and sys.argv[2] in SURFACES:
        out, sys.stdout = sys.stdout, sys.stderr
        try:
            result = work(sys.argv[2], Path.cwd().resolve())
            print(canonical(result).decode(), file=out, flush=True)
        except EvidenceError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        return 0
    require(len(sys.argv)==1, "unknown edit-observation argument")
    results = {}
    with TemporaryDirectory(prefix="muse-edit-v50-") as directory:
        for mode in SURFACES:
            root = (Path(directory)/mode).resolve()
            root.mkdir()
            process = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()),
                                      "--synthetic-worker", mode], env=fresh_environment(root), cwd=root,
                                     stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, timeout=360, check=True)
            results[mode] = json.loads(process.stdout)
    supplied = os.environ.get("GITHUB_SHA", "")
    require(not supplied or re.fullmatch(r"[a-f0-9]{40}", supplied), "invalid public checkout SHA")
    for mode, result in results.items():
        warmup = result.pop("transaction_warmup")
        print("MUSEWISH_EDIT_V50_ROW " + canonical(dict(mode=mode, warmup=True, **warmup)).decode())
        for row in result.pop("completed_edits"):
            print("MUSEWISH_EDIT_V50_ROW " + canonical(dict(mode=mode, warmup=False, **row)).decode())
        result["warmup_g5"] = warmup["g5"]
    print("MUSEWISH_EDIT_V50 " + canonical(dict(schema="musewish/edit-v50-observation/1",
          commit=supplied or None, comparison=False, eligible_for_promotion=False,
          fixture=dict(tracks=9, seconds=54.68, meter="6/8", sample_rate=RATE), modes=results)).decode())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
