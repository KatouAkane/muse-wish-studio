"""Structured project operations for the installed MCP server and CLI."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from backend.project_store import ProjectStore, RevisionConflictError


def configure_parser(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("action", choices=["bind", "snapshot", "lock", "preview","engine"])
    parser.add_argument("--engine")
    parser.add_argument("--project-id")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--section")
    parser.add_argument("--locked", choices=["true", "false"])
    parser.add_argument("--revision", type=int)
    parser.add_argument("--seconds", type=float, default=14)
    parser.set_defaults(func=run)


def run(args: argparse.Namespace) -> int:
    """Serve the installed MCP plugin through the same project boundary as the API."""
    try:
        store = ProjectStore(args.projects_dir, bind_root=args.action == "bind")
        if args.action == "bind":
            payload = {"roots": [(str(volume), file_id) for volume, file_id in store._roots]}
        elif args.action == "snapshot":
            payload = store.console_snapshot(args.project_id, strict=args.strict)
            from studio_core.audio.engine_router import hardware_gb, recommend_tier
            from studio_core.providers import provider_status
            choice = provider_status()["tier"]
            payload["tier"] = recommend_tier(hardware_gb({})) if choice<0 else choice
        elif args.action=="engine":
            from studio_core.audio.engine_router import GREEN_ENGINE_CATALOG, REMOTE
            from studio_core.providers import provider_status
            if args.engine not in GREEN_ENGINE_CATALOG and args.engine not in REMOTE:
                raise ValueError("Unknown engine")
            if args.engine in REMOTE and not provider_status()["gpu"]["configured"]:
                raise ValueError("请先在工作台配置远程 GPU")
            project = store.load_project(args.project_id)
            project.engine_mode = args.engine
            store.save_project(project, expected_revision=args.revision,summary="切换引擎")
            payload = {"engine":args.engine}
        elif args.action == "lock":
            locked = None if args.locked is None else args.locked == "true"
            project = store.toggle_section_lock(args.project_id, args.section, locked, args.revision)
            section = next(sec for sec in project.blueprint.sections if sec.id == args.section)
            payload = {"section_id": section.id, "locked": section.locked, "revision": project.revision}
        else:
            payload = _project_audio_preview(store, args.project_id, args.seconds)
    except (OSError, ValueError, RevisionConflictError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(payload, ensure_ascii=False))
    return 0


def _project_audio_preview(store: ProjectStore, project_id: str, seconds: float) -> dict[str, Any]:
    import base64
    import io
    import wave

    import numpy as np
    import soundfile as sf

    from backend._project_transactions import read_project
    from studio_core.audio.engine_router import MAX_GPU_AUDIO_BYTES
    from studio_core.safe_fs import open_session_file

    project_id = store.validate_project_id(project_id)
    try:
        with store.project_session(project_id, stable=True) as directory:
            project = read_project(directory)
            master = project.artifacts.get("master_wav") or "audio/master.wav"
            with open_session_file(directory, master, max_bytes=MAX_GPU_AUDIO_BYTES) as stream:
                with sf.SoundFile(stream) as audio:
                    sample_rate = audio.samplerate
                    if audio.channels not in (1, 2) or not 8000 <= sample_rate <= 192000:
                        raise ValueError("Unsupported preview WAV format")
                    total = audio.frames / sample_rate
                    frames = min(audio.frames, int(max(2, min(seconds, 18)) * sample_rate))
                    samples = audio.read(frames, dtype="float32", always_2d=True).mean(axis=1)
    except (OSError, ValueError, RuntimeError) as exc:
        return {"available": False, "reason": str(exc)}
    if not len(samples):
        return {"available": False, "reason": "Empty WAV audio"}
    count = max(1, int(len(samples) * 16000 / sample_rate))
    positions = np.arange(count, dtype=np.float64) * sample_rate / 16000
    mono = np.interp(positions, np.arange(len(samples)), samples)
    pcm = np.clip(mono, -1, 1)
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        wav.writeframes(np.rint(pcm * 32767).astype("<i2").tobytes())
    data = output.getvalue()
    return {"available": True, "project_id": project_id, "size_bytes": len(data), "sample_rate": 16000,
            "duration_sec": round(count / 16000, 2), "total_duration_sec": round(total, 2),
            "data_uri": "data:audio/wav;base64," + base64.b64encode(data).decode("ascii")}



def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--projects-dir")
    configure_parser(parser)
    return run(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
