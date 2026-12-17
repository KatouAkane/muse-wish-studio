"""G18: produce and check synthetic C/D evidence by invoking the real G16 CLI."""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
import re
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
CLI = REPO / "studio_cli.py"
sys.path.insert(0, str(REPO))
from studio_core.safe_fs import directory_session, open_session_file, write_session_file

FPS, RATE, SECONDS, BPM = 24, 24_000, 12, 128
N = SECONDS * RATE
NFRAMES = SECONDS * FPS
CUTS = (0., 4.125, 8.255)
STATES = {"closed", "half_a_e", "open_a_o"}
WINDOWS = (((8, 22), (108, 139)), ((28, 43), (205, 232)))
C = "C/anime_timing_grid.json"
D = "D/dialogue_mix_manifest.json"
WAV = "D/mixed_master.wav"
INPUT = "synthetic-inputs"
EVIDENCE = "audio_evidence.json"
SOURCES = ("reference.wav", "primary.wav", "secondary.wav")
FILES = (C, D, WAV, "D/dialogue.ass", "D/dialogue.vtt", *(f"{INPUT}/{x}" for x in SOURCES))
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")
RESERVED = {"AUX", "CON", "NUL", "PRN", *(f"{p}{i}" for p in ("COM", "LPT") for i in range(1, 10))}
PLATFORM_ENV = ("PATH", "HOME", "USERPROFILE", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR",
                "APPDATA", "LOCALAPPDATA", "LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH")


def require(condition: bool, diagnostic: str) -> None:
    if not condition:
        raise ValueError(diagnostic)


def fixture():
    t = np.arange(N, dtype=np.float64) / RATE
    onset = (t - .13) % (60 / BPM)
    clicks = np.where(t >= .13, .9 * np.exp(-onset / .018) * (onset < .07), 0.)
    amp = np.where(t < CUTS[1], .064, np.where(t < CUTS[2], .2, .36))
    reference = amp * (1. + clicks) * np.sin(2 * np.pi * 311 * t)

    def voice(windows, frequency):
        signal = np.zeros(N, dtype=np.float64)
        for first, last in windows:
            a, b = (x * (RATE // FPS) for x in (first, last))
            local = np.arange(b - a, dtype=np.float64) / RATE
            remaining = (b - a - 1) / RATE - local
            shape = np.clip(local / .025, 0, 1) * np.clip(remaining / .025, 0, 1)
            step = np.clip((local - len(local) / RATE / 2 + .015) / .030, 0, 1)
            carrier = np.sin(2 * np.pi * frequency * local) + .20 * np.sin(2 * np.pi * 3 * frequency * local)
            signal[a:b] = shape * (.034 + .126 * step) * carrier
        return signal

    return reference, voice(WINDOWS[0], 191), voice(WINDOWS[1], 132)


def write_pcm(handle, audio) -> None:
    pcm = np.rint(audio * 32768).clip(-32768, 32767).astype("<i2")
    with wave.open(handle, "wb") as f:
        f.setparams((1, 2, RATE, N, "NONE", "not compressed"))
        f.writeframes(pcm.tobytes())


def invoke(command: tuple[str, ...], inputs: Path, out: Path, manifest: str) -> int:
    env = {key: os.environ[key] for key in PLATFORM_ENV if key in os.environ}
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
    run = subprocess.run(
        [sys.executable, "-B", str(CLI), *command, "--input-root", str(inputs), "--out-dir", str(out)],
        cwd=REPO, env=env, capture_output=True, text=True, encoding="utf-8", timeout=60, check=False,
    )
    require(run.returncode == 0, f"G16 {command[0]} exited {run.returncode}")
    require(json.loads(run.stdout) == {"manifest": str(out / manifest)}, f"Unexpected {command[0]} result")
    return run.returncode


def read(root, name: str) -> bytes:
    with open_session_file(root, name, max_bytes=2_000_000) as src:
        data = src.read(2_000_001)
    require(len(data) <= 2_000_000, "Evidence member exceeds the read budget")
    return data


def duck_plateau(root, decoded: np.ndarray) -> float:
    """Compare BGM components in one spoken/one quiet window of the same section."""
    with wave.open(io.BytesIO(read(root, f"{INPUT}/{SOURCES[0]}")), "rb") as source:
        require((source.getnchannels(), source.getsampwidth(), source.getframerate(), source.getnframes())
                == (1, 2, RATE, N), "Invalid synthetic PCM reference for ducking witness")
        ref = np.frombuffer(source.readframes(N), dtype="<i2").astype(np.float64) / 32768.
    require(len(ref) == N, "Truncated synthetic PCM reference")
    mono = decoded.mean(axis=1, dtype=np.float64)

    def component(lo: float, hi: float) -> float:
        sl = slice(round(lo * RATE), round(hi * RATE))
        t = np.arange(sl.start, sl.stop) / RATE
        bases = [ref[sl]]
        # The synthetic primary stem contains these two tone frequencies. Fitting
        # both phases rejects its contribution without using the internal duck envelope.
        for f in (191, 573):
            phase = 2 * np.pi * f * t
            bases.extend((np.sin(phase), np.cos(phase)))
        coeff, *_ = np.linalg.lstsq(np.column_stack(bases), mono[sl], rcond=None)
        return float(coeff[0])

    spoken, quiet = component(4.68, 4.90), component(6.15, 6.40)
    require(min(spoken, quiet) > 0, "BGM component not recovered from synthetic PCM")
    db = 20 * math.log10(spoken / quiet)
    require(-9 <= db <= -6, "Published BGM duck plateau outside the G16 range")
    return db


def receipt_levels(dialogue: dict, measured_lufs: float, measured_dbtp: float) -> tuple[float, float]:
    """Check the remeasured bytes, but preserve the exact signed-off D values."""
    require(-15 <= measured_lufs <= -13 and measured_dbtp <= -1,
            "Published PCM failed the G16 loudness/true-peak bounds")
    wire_lufs, wire_dbtp = dialogue["integrated_lufs"], dialogue["true_peak_dbtp"]
    require(-15 <= wire_lufs <= -13 and wire_dbtp <= -1
            and abs(measured_lufs - wire_lufs) <= 1e-6 and abs(measured_dbtp - wire_dbtp) <= 1e-6,
            "D loudness claims disagree with its published PCM")
    return wire_lufs, wire_dbtp


def verify(root, roles: tuple[str, str]) -> dict:
    timing, dialogue = (json.loads(read(root, name)) for name in (C, D))
    require(set(timing) == {"schema_version", "fps", "bpm", "duration_sec", "beat_frames_24fps",
                            "section_markers", "recommended_cut_frames_24fps"}, "C fields changed")
    require(set(dialogue) == {"schema_version", "fps", "tracks", "mixed_master_wav", "subtitles_ass",
                              "subtitles_vtt", "integrated_lufs", "true_peak_dbtp"}, "D fields changed")
    require(all(doc["schema_version"] == "1.0" and type(doc["fps"]) is int and doc["fps"] == FPS
                for doc in (timing, dialogue)), "C/D must share the frozen 24 fps contract")
    require(timing["duration_sec"] == SECONDS, "C duration differs from source")
    bpm_error = abs(timing["bpm"] - BPM)
    require(bpm_error <= 1., "C BPM error exceeds 1 BPM")

    beats, cuts, markers = (timing[k] for k in ("beat_frames_24fps", "recommended_cut_frames_24fps",
                                               "section_markers"))
    require(all(isinstance(values, list) and all(type(i) is int and 0 <= i < NFRAMES for i in values)
                and values == sorted(set(values)) for values in (beats, cuts)), "Unordered or invalid C frames")
    require(len(beats) >= 24 and beats[0] == 3, "Synthetic reference pickup or beat train lost")
    require([m["label"] for m in markers] == ["intro", "buildup", "drop_chorus"], "C section ordering changed")
    cut_error = max(abs(m["sec"] - s) for m, s in zip(markers, CUTS))
    require(cut_error <= .050, "C section-cut error exceeds 50 ms")
    for m in markers:
        require(set(m) == {"label", "sec", "frame_24fps"}
                and m["frame_24fps"] == math.floor(m["sec"] * FPS + .5)
                and m["frame_24fps"] in cuts, "C seconds/frame/cut clock mismatch")

    require(dialogue["mixed_master_wav"] == "mixed_master.wav"
            and dialogue["subtitles_ass"] == "dialogue.ass" and dialogue["subtitles_vtt"] == "dialogue.vtt",
            "D relative assets changed")
    require(read(root, "D/dialogue.ass").startswith(b"[Script Info]") and read(root, "D/dialogue.vtt") == b"WEBVTT\n\n",
            "D missing valid G16 subtitle sidecars")
    require(set(dialogue["tracks"]) == set(roles), "D must publish exactly the two requested roles")
    tracks = []
    for role, windows in zip(roles, WINDOWS):
        track = dialogue["tracks"][role]
        require(set(track) == {"mouth_track_24fps"}, "D role fields changed")
        seq = track["mouth_track_24fps"]
        require(isinstance(seq, list) and len(seq) == NFRAMES and set(seq) == STATES, "D mouth length/states invalid")
        active = {i for i, state in enumerate(seq) if state != "closed"}
        allowed = {i for first, last in windows for i in range(first, last)}
        require(active <= allowed, f"Unscheduled mouth activity for {role}")
        for first, last in windows:
            require(seq[first + 3] == "half_a_e" and seq[last - 4] == "open_a_o",
                    f"Expected half/open witness frames absent for {role}")
        tracks.append(active)
    require(not tracks[0] & tracks[1], "Synthetic speakers should never overlap")

    with wave.open(io.BytesIO(read(root, WAV)), "rb") as mixed:
        require((mixed.getframerate(), mixed.getnframes(), mixed.getsampwidth(), mixed.getnchannels(),
                 mixed.getcomptype()) == (RATE, N, 2, 2, "NONE"), "D master is not aligned stereo PCM16")
        raw = mixed.readframes(N)
    require(len(raw) == N * 4, "D master is truncated")
    decoded = np.frombuffer(raw, dtype="<i2").reshape(-1, 2).astype(np.float32) / 32768.
    from studio_core.anime_loudness import integrated_lufs, true_peak
    lufs, dbtp = receipt_levels(dialogue, integrated_lufs(decoded, RATE),
                                20 * math.log10(max(true_peak(decoded), 1e-12)))
    plateau_db = duck_plateau(root, decoded)
    return {
        "synthetic": True, "fps": FPS, "sample_rate_hz": RATE, "sample_frames": N, "picture_frames": NFRAMES,
        "timing": C, "dialogue": D, "mix": WAV,
        "bpm_error": round(bpm_error, 6), "max_cut_error_ms": round(cut_error * 1000, 6),
        "duck_plateau_db": plateau_db, "speech_windows_24fps": dict(zip(roles, WINDOWS)),
        "integrated_lufs": lufs, "true_peak_dbtp": dbtp, "active_frames": dict(zip(roles, map(len, tracks))),
        "sha256": {name: hashlib.sha256(read(root, name)).hexdigest() for name in FILES},
    }


def produce(out: Path, roles: tuple[str, str]) -> dict:
    require(all(ID.fullmatch(role) for role in roles) and roles[0].casefold() != roles[1].casefold(),
            "Provide two distinct ASCII character IDs")
    require(".." not in out.parts and ID.fullmatch(out.name) and out.name.upper() not in RESERVED,
            "Provide a simple new output directory under an existing trusted external parent")
    out = out.absolute()
    destination = out.resolve(strict=False)
    protected = (REPO, (Path.home() / ".gemini" / "config").resolve(strict=False))
    require(not any(destination.is_relative_to(path) for path in protected),
            "Evidence cannot be written inside the source or plugin tree")
    with directory_session(out.parent) as parent:
        identity = None
        try:
            with parent.new_directory(out.name) as root:
                identity = root.identity
                with root.new_directory(INPUT) as inputs:
                    for name, samples in zip(SOURCES, fixture()):
                        write_session_file(inputs, name, lambda fh: write_pcm(fh, samples))
                opts = tuple(option for role, name in zip(roles, SOURCES[1:])
                             for option in ("--dialogue", f"{role}={name}"))
                timing_code = invoke(("ingest-audio", SOURCES[0]), out / INPUT, out / "C", Path(C).name)
                mix_code = invoke(("mix-dialogue", SOURCES[0], *opts, "--duck-db", "7.5"),
                                  out / INPUT, out / "D", Path(D).name)
                result = verify(root, roles)
                result["exit_codes"] = {"ingest-audio": timing_code, "mix-dialogue": mix_code}
                # The supplemental ready marker is only published after both real CLI calls and all checks.
                payload = (json.dumps(result, sort_keys=True, allow_nan=False, indent=2) + "\n").encode("utf-8")
                write_session_file(root, EVIDENCE, lambda fh: fh.write(payload))
            return result
        except BaseException:
            if identity is not None:
                try:
                    parent.remove(out.name, expected=identity, recursive=True)
                except (OSError, ValueError):
                    pass
            raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--primary-id", default="iris")
    parser.add_argument("--secondary-id", default="twin")
    args = parser.parse_args()
    try:
        evidence = produce(args.out_dir, (args.primary_id, args.secondary_id))
    except (ValueError, TypeError, OSError, KeyError, wave.Error, EOFError, subprocess.TimeoutExpired) as exc:
        print(f"G18 audio evidence: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(evidence, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
