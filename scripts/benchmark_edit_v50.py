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


def jump_evidence(stereo, np):
    """Independently report the first chunk that would trip the unchanged G5 jump clause."""
    for base in range(0, len(stereo)-1, 131072):
        block = stereo[base:base+131073]
        delta = np.abs(block[1:] - block[:-1])
        peak = float(delta.max(initial=0))
        if peak <= .5:
            continue
        pos, channel = map(int, np.unravel_index(delta.argmax(), delta.shape))
        around = delta[max(0,pos-16):pos+17, channel]
        mean = float(around.mean())
        if peak > 1.25 or peak > 8*mean:
            return dict(frame=base+pos, channel=channel, peak=peak, mean=mean,
                        ratio=peak/mean if mean else None,
                        chunk_offset=pos, local_count=len(around),
                        branch="absolute" if peak>1.25 else "local_ratio")
    return None


def motion_window(x, frame, ch, np, radius=32):
    a, b = max(0,frame-radius), min(len(x),frame+radius+2)
    local = x[a:b,ch].astype(float)
    require(len(local)>1, "diagnostic frame outside track")
    derivative = np.abs(np.diff(local))
    at = frame-a
    rms = float(np.sqrt(np.mean(local*local)))
    return dict(jump_at_frame=float(derivative[at]), max_local_jump=float(derivative.max()),
                rms=rms, dc=float(local.mean()), peak=float(np.abs(local).max()))


def g5_pinned_wet(w, store, project, np):
    """Read the exact committed synthetic stereo PCM16, not a fresh renderer output."""
    pid = project["project_id"]
    c = project["render_manifests"]["audio"]
    generation = c["generation_id"]
    require(w.GENERATION.fullmatch(generation), "invalid frozen evidence generation")
    with store.project_session(pid, stable=True) as directory:
        durable = w.read_project(directory)
        require(durable.revision==project["revision"] and durable.render_manifests["audio"]==c,
                "diagnostic generation changed")
        with directory.directory(("audio",generation)) as audio:
            _, master_raw = w.pinned_bytes(audio,"master.wav",32<<20)
            _, vocal_raw = w.pinned_bytes(audio, "stems/vocal.wav",32<<20)
    rate = c["sample_rate"]
    require(all(w.canonical_pcm16_info(raw[:44])==(rate, len(raw)-44) for raw in (master_raw,vocal_raw))
            and len(vocal_raw)==len(master_raw), "diagnostic WAV is not canonical")
    def decoded(raw):
        return np.frombuffer(raw, dtype="<i2", offset=44).reshape(-1,2).astype(float)/32768.
    return decoded(master_raw), decoded(vocal_raw)


def g5_local_witness(report, old_dry, new_dry, old_wet, new_wet, blob, rate, np):
    """Only the synthetic edit: never print paths, lyrics, media or raw samples."""
    master, wet_vocal = new_wet
    point = jump_evidence(master, np)
    gate = report["gates"]["G5_acoustic_clarity"]
    require(("拼接爆音" in gate["summary"]) == (point is not None), "diagnostic replay differs from G5")
    if point is None:
        return None
    a,b = [round(rate*blob[k]/1000) for k in ("start_ms","end_ms")]
    frame,channel = point["frame"],point["channel"]
    if frame+1<a: scope = "before"
    elif frame>=b: scope = "after"
    elif frame < a+round(.055*rate): scope = "onset"
    elif frame+1 >= b-round(.04*rate): scope = "release"
    else: scope = "interior"
    if frame+1==a or frame+1==b:
        scope = "exact_edge"
    return dict(**point, slot_start=a, slot_end=b, region=scope,
                nearest_edge_frames=min(abs(frame-a),abs(frame-b)),
                dry_before=motion_window(old_dry,frame,channel,np),
                dry_after=motion_window(new_dry,frame,channel,np),
                vocal_wet_before=motion_window(old_wet[1],frame,channel,np),
                vocal_wet_after=motion_window(wet_vocal,frame,channel,np),
                master_before=motion_window(old_wet[0],frame,channel,np),
                master_after=motion_window(master,frame,channel,np))


def independent_pitch_windows(samples, begin, end, sr, np):
    """Read physical dry audio without knowing the score pitch, F0 estimate or desired edit."""
    from scipy.signal import find_peaks

    width = round(.046*sr)
    require(0 <= begin < end <= len(samples) and end-begin >= 2*width, "not enough dry note for pitch witness")
    output = []
    for part in (.25,.375,.5,.625,.75):
        center = begin + round(part*(end-begin))
        start = center-width//2
        y = samples[start:start+width].astype(float).mean(axis=1)
        y -= y.mean()
        size = 1 << (16*width-1).bit_length()
        amplitude = np.abs(np.fft.rfft(y*np.hanning(width), n=size))
        spacing = sr/size
        lower, upper = math.ceil(68/spacing), min(len(amplitude)-1, math.floor(4000/spacing))
        scale = float(amplitude[lower:upper+1].max(initial=0.))
        strongest = []
        if scale > 1e-8:
            peaks = find_peaks(amplitude, height=.05*scale)[0]
            peaks = [i for i in peaks if lower <= i <= upper]
            for i in sorted(peaks, key=lambda i: amplitude[i], reverse=True)[:14]:
                left, center_mag, right = map(float, amplitude[i-1:i+2])
                denom = left-2*center_mag+right
                sub = .5*(left-right)/denom if denom < -1e-12 else 0.
                freq = (i+max(-.5,min(.5,sub)))*spacing
                strongest.append((freq, center_mag/scale))
        fundamental = coverage = None
        if strongest:
            lines = np.array([row[0] for row in strongest])
            relative = np.array([row[1] for row in strongest])
            powers = np.square(relative)
            total = np.sum(powers)
            tolerance = np.maximum(6., .013*lines)
            fits = []
            for line in lines:
                for partial in range(1, 13):
                    proposal = line/partial
                    if not 68 <= proposal <= 1100:
                        continue
                    harmonics = np.rint(lines/proposal)
                    mask = (harmonics>=1) & (harmonics<=20) & (np.abs(lines-harmonics*proposal)<=tolerance)
                    if not np.any(mask):
                        continue
                    if len(lines)>1 and len(set(harmonics[mask]))<2:
                        continue
                    # A low common divisor can fit weak unrelated lines and
                    # accidentally outrank the dominant harmonic family. Admit
                    # actual strong first harmonics, or adjacent strong orders
                    # (missing fundamental). One fifth of peak amplitude is
                    # about -14 dB, independent of score, target and QA rules.
                    support = {int(order) for order in harmonics[mask & (relative>=.20)]}
                    if 1 not in support and not any(order+1 in support for order in support):
                        continue
                    n, selected, power = harmonics[mask], lines[mask], powers[mask]
                    fitted = float(np.sum(n*selected*power)/np.sum(n*n*power))
                    if not 68 <= fitted <= 1100:
                        continue
                    explained = float(np.sum(power)/total)
                    fits.append((explained, fitted))
            if fits:
                best = max(value for value, _ in fits)
                # Subharmonics can explain the same partials. Prefer the largest
                # spacing only among similarly supported fits; never use the target.
                coverage, fundamental = max((value,freq) for value,freq in fits if value==best)
                if coverage < .70:
                    fundamental = None

        t0, f0, confidence = None, None, None
        lag_min, lag_max = math.ceil(sr/1100), min(width//3, math.floor(sr/68))
        if np.max(np.abs(y), initial=0.) > .0003 and lag_max > lag_min:
            ref = y[:width-lag_max]
            error = np.empty(lag_max+1)
            error[0] = 0
            for lag in range(1, lag_max+1):
                delta = ref-y[lag:lag+len(ref)]
                error[lag] = np.dot(delta, delta)
            cumulative = np.cumsum(error)
            normalized = error*np.arange(lag_max+1)/np.maximum(cumulative,1e-18)
            minima = [i for i in find_peaks(-normalized)[0] if lag_min<=i<lag_max and normalized[i]<=.22]
            if minima:
                j = minima[0]
                left, center_err, right = map(float, normalized[j-1:j+2])
                denom = left-2*center_err+right
                offset = .5*(left-right)/denom if denom > 1e-12 else 0.
                t0 = j+max(-.5,min(.5,offset))
                f0, confidence = sr/t0, center_err
        output.append(dict(center_frame=center,
                           peaks=[dict(hz=round(f,2), relative_db=round(20*math.log10(g),2))
                                  for f,g in strongest[:6]],
                           harmonic_hz=None if fundamental is None else round(fundamental,2),
                           harmonic_power_covered=None if coverage is None else round(coverage,4),
                           first_period_frames=None if t0 is None else round(t0,3),
                           period_hz=None if f0 is None else round(f0,2),
                           period_error=None if confidence is None else round(confidence,4)))
    def median(key):
        found = [row[key] for row in output if row[key] is not None]
        return round(float(np.median(found)),2) if len(found)>=3 else None
    return dict(harmonic_hz=median("harmonic_hz"), period_hz=median("period_hz"), windows=output)


def assess_independent_pitch(before, after, target, semitones):
    # Comparison is deliberately separate from waveform estimation.
    desired = 440 * 2**((target-69)/12)
    signals = ("harmonic_hz", "period_hz")
    target_errors, observed = {}, {}
    for key in signals:
        old,new = before[key],after[key]
        target_errors[key] = round(1200*math.log2(new/desired),1) if new is not None else None
        observed[key] = round(12*math.log2(new/old),3) if old is not None and new is not None else None
    qualified = all(target_errors[k] is not None and abs(target_errors[k])<=100
                    and observed[k] is not None and abs(observed[k]-semitones)<=1 for k in signals)
    return dict(target_hz=round(desired,2), cents_from_target=target_errors,
                actual_semitones=observed, qualified=qualified)


def large_shift_witness(w, store, request, live, storyboard, encode, np, semitones):
    """One cold synthetic-song probe; each sign uses its own disposable app and storage."""
    created, _, _ = request("POST", "/api/wish", canonical(w.WISH_FIXTURE))
    path = "/api/projects/" + created["project"]["project_id"]
    rendered, _, _ = request("POST", path+"/render", canonical(dict(
        engine_mode="symbolic_whitebox", sample_rate=RATE, run_qa=True, prefer_edge_tts=False)))
    project = rendered["project"]
    rev = project["revision"]
    bp = w.WishBlueprint.from_dict(project["blueprint"])
    names = {t.name for t in bp.tracks_mix}
    require((len(names), bp.duration_seconds(), bp.time_sig, RATE)==w.FIXTURE,
            "large shift synthetic fixture changed")
    base, dry = w.read_evidence(store, project, rendered["qa_report"], names)
    old_wet = g5_pinned_wet(w,store,project,np)
    analysis, _, _ = request("GET", path+"/vocal-pitch")
    unlocked = {s.id for s in bp.sections if not s.locked}
    anchor = next((b for b in analysis["blobs"] if b["section"] in unlocked
                   and type(b.get("line")) is int and 24<=round(b["center"])+semitones<=100), None)
    require(anchor is not None and analysis["revision"]==rev, "no stable large shift anchor")
    section = anchor["section"]
    start, end = live.window(bp, section, RATE, len(dry))
    lo, hi = phrase_window(storyboard(bp)["words"], section, anchor, start, end)
    target = round(anchor["center"])+semitones
    body = canonical(dict(revision=rev, section=section, blob=anchor["id"], target=target, strength=1.0))
    clip, hdr, _ = request("POST", path+"/vocal-tune-preview", body, binary=True)
    require(hdr.get("X-Revision")==str(rev) and hdr.get("X-Start-Frame")==str(lo)
            and hdr.get("X-End-Frame")==str(hi), "large shift preview scope changed")
    fresh = store.load_project(project["project_id"])
    require(fresh.revision==rev and fresh.render_manifests["audio"]==project["render_manifests"]["audio"],
            "large shift preview committed work")
    reply, _, _ = request("POST", path+"/vocal-tune", body)
    committed, new_dry = w.read_evidence(store, reply["project"], reply["qa_report"], names, previous=base)
    require(reply["project"]["revision"]==rev+1 and clip==encode(new_dry[lo:hi], RATE)
            and all(committed["dry_manifest_hashes"][k]==base["dry_manifest_hashes"][k]
                    for k in names-{"vocal"}), "large shift publication or preview identity disagrees")
    detected, _, _ = request("GET", path+"/vocal-pitch")
    refined = next((b["center"] for b in detected["blobs"] if b["id"]==anchor["id"]), None)
    require(detected["revision"]==rev+1, "large shift F0 measurement stale")
    qa = reply["qa_report"]
    a,b = [round(RATE*anchor[k]/1000) for k in ("start_ms","end_ms")]
    physical_before = independent_pitch_windows(dry,a,b,RATE,np)
    physical_after = independent_pitch_windows(new_dry,a,b,RATE,np)
    independent = assess_independent_pitch(physical_before,physical_after,target,semitones)
    return dict(semitones=semitones, before=anchor["center"], target=target, after=refined,
                physical_before=physical_before, physical_after=physical_after, independent_f0=independent,
                preview_matches=True, preview_sha256=sha(clip), gates=gate_values(qa,w.GATES),
                g5=g5_values(qa), first_jump=g5_local_witness(qa,dry,new_dry,old_wet,
                   g5_pinned_wet(w,store,reply["project"],np),anchor,RATE,np))


def work(mode, root, diagnostic=False, large_shift=None):
    app, w, store, uvicorn, peer, live, np, storyboard, encode = evidence_source(root)
    with loopback(app, uvicorn, peer) as request:
        if large_shift is not None:
            return large_shift_witness(w,store,request,live,storyboard,encode,np,large_shift)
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
        diagnose = diagnostic and mode=="vocal-tune"
        old_wet = g5_pinned_wet(w,store,project,np) if diagnose else None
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
            if diagnose:
                new_wet = g5_pinned_wet(w,store,updated,np)
                row["first_jump"] = g5_local_witness(qa,voice,samples,old_wet,new_wet,blob,RATE,np)
                old_wet = new_wet
            if ordinal:
                commits.append(elapsed)
                rows.append(row)
            else:
                require(encode(samples[lo:hi], RATE)==last, "last audition differs from real primer commit")
                warmup = row
            project, previous, voice = updated, physical, samples
        return dict(phrase=summarize(previews, True), transaction=summarize(commits, False),
                    last_preview_matches_primer=True, last_preview_sha256=sha(last), phrase_frames=hi-lo,
                    g5_cold=g5_values(rendered["qa_report"]), transaction_warmup=warmup,
                    completed_edits=rows, runtime=w.runtime())


def main():
    if sys.argv[1:2]==["--synthetic-worker"] and len(sys.argv) in (3,4) and sys.argv[2] in SURFACES:
        option = sys.argv[3] if len(sys.argv)==4 else ""
        large = {"--large-up": 7, "--large-down": -7}
        require(not option or sys.argv[2]=="vocal-tune" and option in ("--diagnose-g5", *large),
                "unknown synthetic worker argument")
        out, sys.stdout = sys.stdout, sys.stderr
        try:
            result = work(sys.argv[2], Path.cwd().resolve(), option=="--diagnose-g5", large.get(option))
            print(canonical(result).decode(), file=out, flush=True)
        except EvidenceError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        return 0
    require(sys.argv[1:] in ([],["--diagnose-g5"]), "unknown edit-observation argument")
    diagnostic = bool(sys.argv[1:])
    results = {}
    with TemporaryDirectory(prefix="muse-edit-v50-") as directory:
        def run(mode, label, *extra):
            root = (Path(directory)/label).resolve()
            root.mkdir()
            process = subprocess.run([sys.executable, "-I", "-B", str(Path(__file__).resolve()),
                                      "--synthetic-worker", mode, *extra], env=fresh_environment(root), cwd=root,
                                     stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, timeout=360, check=True)
            return json.loads(process.stdout)
        if diagnostic:
            results["vocal-tune"] = run("vocal-tune", "g5-repeated", "--diagnose-g5")
            results["large"] = [run("vocal-tune", "g5-plus7", "--large-up"),
                                run("vocal-tune", "g5-minus7", "--large-down")]
        else:
            for mode in SURFACES:
                results[mode] = run(mode, mode)
    supplied = os.environ.get("GITHUB_SHA", "")
    require(not supplied or re.fullmatch(r"[a-f0-9]{40}", supplied), "invalid public checkout SHA")
    if diagnostic:
        mode = "vocal-tune"
        result = results[mode]
        for row in [result["transaction_warmup"], *result["completed_edits"]]:
            print("MUSEWISH_G5_DIAGNOSTIC_ROW " + canonical(dict(
                commit=supplied or None, ordinal=row["ordinal"], payload_ordinal=row["payload_ordinal"],
                gates=row["gates"], g5=row["g5"], first_jump=row.get("first_jump"))).decode())
        print("MUSEWISH_G5_LARGE_SHIFT " + canonical(dict(commit=supplied or None,
              probes=results["large"], diagnostic_not_timed=True)).decode())
        return 0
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
