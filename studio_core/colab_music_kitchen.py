"""Compile portable music jobs. No model imports, installs or credentials."""
from __future__ import annotations

import json
import re

from .anime_timing import FPS

# First operation is the engine default.
ENGINES = {
    "ace_step_1_5": ("MIT", ("song", "cover", "accompaniment")),
    "diffrhythm_2": ("Apache-2.0", ("long_song",)),
    "heartmula": ("Apache-2.0", ("arrangement",)),
    "mmaudio": ("MIT", ("foley",)),
    "magenta_realtime": ("Apache-2.0 / Weights CC-BY-4.0", ("realtime_accompaniment", "jam_stream")),
    "yue2_3b": ("Apache-2.0", ("song", "flat_master")),
}
TIERS = {"8GB": 8, "L4": 24, "A100": 80}
_YUE2_LANGS = frozenset({"ja", "zh", "en"})


def _text(value, limit):
    if type(value) is not str or not 0 < len(value.strip()) <= limit or "\0" in value:
        raise ValueError("Invalid kitchen text")
    return value.strip()


def _foley(storyboard):
    if (type(storyboard) is not dict or type(storyboard.get("fps")) is not int
            or storyboard["fps"] != FPS):
        raise ValueError("Expected a Flow storyboard at 24 fps")
    frames, events = storyboard.get("duration_frames"), storyboard.get("events")
    if (type(frames) is not int or not 1 <= frames <= FPS * 600
            or type(events) is not list or not 1 <= len(events) <= 1024):
        raise ValueError("Invalid Foley duration or event count")
    jobs = []
    for row in events:
        if type(row) is not dict or row.keys() != {"start_frame", "duration_frames", "prompt"}:
            raise ValueError("Invalid Foley event")
        start, length = row["start_frame"], row["duration_frames"]
        if (type(start) is not int or type(length) is not int
                or not 0 <= start < start + length <= frames):
            raise ValueError("Foley event outside storyboard")
        jobs.append(dict(start_frame=start, duration_frames=length, prompt=_text(row["prompt"], 512),
                         start_sample=start * 2000, end_sample=(start + length) * 2000))
    return dict(fps=FPS, duration_frames=frames, sample_rate_hz=48000,
                events=sorted(jobs, key=lambda event: event["start_frame"]))


def compile_colab_music_kitchen(engine: str, *, prompt: str = "", tier: str = "L4",
                                operation: str | None = None, duration_sec: int | None = None,
                                lyrics_lines=None, lang=None, source_wav=None, storyboard=None,
                                overnight_auto_teardown: bool = False, steering_mode: str | None = None,
                                bpm: int | None = None, seed_wav: str | None = None,
                                demucs_post_split: bool | None = None,
                                sample_rate_hz: int | None = None) -> dict:
    if (type(engine) is not str or engine not in ENGINES or type(tier) is not str
            or tier not in TIERS or type(overnight_auto_teardown) is not bool):
        raise ValueError("Invalid music engine, compute tier or teardown policy")
    license_id, operations = ENGINES[engine]
    if operation is None:
        operation = operations[0]
    if operation not in operations or (tier == "8GB" and engine != "ace_step_1_5"):
        raise ValueError("Unsupported engine operation or memory profile")
    job = dict(schema_version="musewish-colab-kitchen/1", engine=engine, license=license_id,
               operation=operation, overnight_auto_teardown=overnight_auto_teardown,
               compute=dict(tier=tier, vram_gb=TIERS[tier], cpu_offload=tier == "8GB",
                            batch_size=1, concurrency=1))
    if engine == "magenta_realtime":
        mode = "text" if steering_mode is None else steering_mode
        if tier not in ("L4", "A100") or mode not in ("text", "audio", "midi", "hybrid"):
            raise ValueError("Invalid Magenta compute tier or steering mode")
        job["steering_mode"] = mode
        if bpm is not None:
            if type(bpm) is not int or not 40 <= bpm <= 240:
                raise ValueError("Expected integer BPM from 40 to 240")
            job["bpm"] = bpm
        if seed_wav is not None or mode in ("audio", "hybrid"):
            if type(seed_wav) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,96}\.wav", seed_wav):
                raise ValueError("Expected a staged seed WAV basename")
            job["seed_wav"] = seed_wav
    elif any(x is not None for x in (steering_mode, bpm, seed_wav)):
        raise ValueError("Only Magenta RealTime accepts steering parameters")
    if engine == "yue2_3b":
        if tier not in ("L4", "A100"):
            raise ValueError("YuE2-3B requires L4 or A100 compute tier")
        post_split = False if demucs_post_split is None else demucs_post_split
        if type(post_split) is not bool:
            raise ValueError("Expected boolean demucs_post_split for YuE2-3B")
        if operation == "flat_master" and post_split:
            raise ValueError("YuE2-3B flat_master forbids Demucs post-split")
        rate = 48000 if sample_rate_hz is None else sample_rate_hz
        if type(rate) is not int or rate not in (44100, 48000):
            raise ValueError("YuE2-3B sample_rate_hz must be 44100 or 48000")
        job["demucs_post_split"] = post_split
        job["sample_rate_hz"] = rate
    elif demucs_post_split is not None or sample_rate_hz is not None:
        raise ValueError("Only YuE2-3B accepts Demucs post-split or sample rate overrides")
    if engine == "mmaudio":
        if prompt or any(x is not None for x in (duration_sec, lyrics_lines, lang, source_wav)):
            raise ValueError("Use storyboard prompts and timing for Foley")
        return {**job, "storyboard": _foley(storyboard), "output": "foley.wav"}
    if storyboard is not None or type(duration_sec) is not int or not 1 <= duration_sec <= 600:
        raise ValueError("Provide a song duration in seconds (1–600)")
    if operation == "cover":
        if type(source_wav) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,96}\.wav", source_wav):
            raise ValueError("Cover requires a staged WAV basename")
        job["source_wav"] = source_wav
    elif source_wav is not None:
        raise ValueError("Only covers accept a source WAV")
    if lang is not None:
        if type(lang) is not str or not re.fullmatch("[a-z]{2,3}(-[A-Za-z]{2,4})?", lang):
            raise ValueError("Invalid language code")
        if engine == "yue2_3b" and lang.split("-", 1)[0] not in _YUE2_LANGS:
            raise ValueError("YuE2-3B supports ja, zh, or en language codes")
        job["lang"] = lang
    lines = [] if lyrics_lines is None else lyrics_lines
    if (type(lines) is not list or len(lines) > 512
            or (lines and (operation == "accompaniment" or engine == "magenta_realtime"))):
        raise ValueError("Invalid lyrics for operation")
    return {**job, "prompt": _text(prompt, 4096), "duration_sec": duration_sec,
            "lyrics_lines": [_text(line, 512) for line in lines], "output": operation + ".wav"}


def colab_cli_commands(job: dict, *, script_name: str = "run_kitchen.py") -> list[str]:
    """Run kitchen_script(job) in a prepared muse-<tier> kernel with workers and WAVs staged.

    Save the script locally first. Only the script controls overnight teardown.
    """
    if (type(script_name) is not str or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,95}\.py", script_name)
            or re.fullmatch(r"(?i:con|prn|aux|nul|com[0-9]|lpt[0-9])\.py", script_name)):
        raise ValueError("Expected a safe Python script basename")
    compute = job.get("compute") if type(job) is dict else None
    tier = compute.get("tier") if type(compute) is dict else None
    if type(tier) is not str or tier not in TIERS:
        raise ValueError("Invalid kitchen compute tier")
    session = "muse-" + tier.lower()
    return [
        f"colab upload -s {session} '{script_name}' '/content/{script_name}'",
        "if ($LASTEXITCODE -ne 0) { throw 'Colab upload failed' }",
        f"'%run -i /content/{script_name}' | colab exec -s {session}",
    ]


def kitchen_script(job: dict) -> str:
    """Bind the job to the host's reviewed engine callable, never to user code."""
    encoded = json.dumps(job, sort_keys=True, allow_nan=False)
    setup = f"import json\njob = json.loads({encoded!r})\n"
    run = "result = music_workers[job['engine']](job)\n"
    if job["overnight_auto_teardown"] is True:
        return setup + "from google.colab import runtime\ntry:\n    " + run + "finally:\n    runtime.unassign()\n"
    return setup + run


def kitchen_notebook(job: dict) -> dict:
    return {"nbformat": 4, "nbformat_minor": 4, "metadata": {"accelerator": "GPU"},
            "cells": [{"cell_type": "markdown", "metadata": {}, "source": [
                "Mount reviewed workers first. Register music_workers[engine] = callable(job) "
                "and stage any cover WAV. Save results to persistent storage before returning."]},
                {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
                 "source": kitchen_script(job).splitlines(keepends=True)}]}
