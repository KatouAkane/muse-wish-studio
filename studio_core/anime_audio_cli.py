"""Own the I/O boundary for offline Wave 1 anime audio commands."""
from __future__ import annotations

import argparse
import json
import re
import sys
import wave
from pathlib import Path

import numpy as np

from .anime_dialogue import mix_dialogue
from .anime_timing import analyze_timing
from .safe_fs import directory_session, open_session_file, write_session_file

_MAX_SAMPLES = 10_000_000
_MAX_INPUT_FLOATS = 24_000_000
_MAX_WAV_BYTES = 4 * 2 * _MAX_SAMPLES + (1 << 20)
_ROLE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")
_OUTPUT = re.compile(r"(?u)[^\W][\w.-]{0,94}[\w]\Z|[^\W]\Z")
_REPO = Path(__file__).resolve().parents[1]
_ASS = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,sans-serif,46,&H00FFFFFF,&H000000FF,&H00111111,&H80000000,0,0,0,0,100,100,0,0,1,2,0,2,120,120,86,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _read_pcm(root, rel: str, remaining: int) -> tuple[int, np.ndarray]:
    if not rel.lower().endswith(".wav"):
        raise ValueError("Use a relative .wav input in the explicit input directory")
    with open_session_file(root, rel, max_bytes=_MAX_WAV_BYTES) as h, wave.open(h, "rb") as f:
        rate, channels, width, n = (f.getframerate(), f.getnchannels(), f.getsampwidth(), f.getnframes())
        if not (16000 <= rate <= 48000 and channels in (1, 2) and width in (2, 3, 4)):
            raise ValueError("Expected uncompressed PCM16/24/32 mono/stereo WAV at 16–48 kHz")
        if not 0 < n <= _MAX_SAMPLES or n * channels > remaining:
            raise ValueError("WAV sample budget exceeded")
        raw = f.readframes(n)
        if len(raw) != n * channels * width:
            raise ValueError("Truncated WAV data")
        if width == 3:
            b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
            v = b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) | (b[:, 2].astype(np.int32) << 16)
            v = (v ^ 0x800000) - 0x800000
        else:
            v = np.frombuffer(raw, dtype="<i2" if width == 2 else "<i4")
        return rate, np.ascontiguousarray(v.reshape(n, channels).astype(np.float32) / float(1 << (8 * width - 1)))


def _dump(data: dict) -> bytes:
    return (json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")


def _output_path(path: str) -> Path:
    raw = Path(path)
    if ".." in raw.parts or not _OUTPUT.fullmatch(raw.name):
        raise ValueError("Provide a simple new output directory below an existing parent")
    out = raw.absolute()
    # Resolved comparison only protects the tree; directory_session independently
    # enforces that no component of the unresolved parent is a symlink/junction.
    dest = out.resolve(strict=False)
    private = Path.home() / ".gemini" / "config"
    for protected in (_REPO, private.resolve(strict=False)):
        if dest.is_relative_to(protected):
            raise ValueError("Cannot publish anime artifacts inside source or plugin trees")
    return out


def _publish(out: Path, texts: dict[str, bytes], *, audio: np.ndarray | None = None, rate: int = 0):
    with directory_session(out.parent) as parent:
        expected = None
        written = []
        try:
            with parent.new_directory(out.name) as dest:
                expected = dest.identity
                if audio is not None:
                    def write_wav(fh):
                        with wave.open(fh, "wb") as w:
                            w.setnchannels(2)
                            w.setsampwidth(2)
                            w.setframerate(rate)
                            w.writeframesraw(audio.tobytes(order="C"))
                    write_session_file(dest, "mixed_master.wav", write_wav)
                    written.append("mixed_master.wav")
                # Manifests are inserted last; consumers never see a ready bundle
                # until every referenced file has been written and flushed.
                for name, content in texts.items():
                    write_session_file(dest, name, lambda fh: fh.write(content))
                    written.append(name)
        except (ValueError, OSError):
            if expected is not None:
                try:
                    with parent.directory((out.name,)) as dest:
                        if dest.identity == expected:
                            for name in reversed(written):
                                dest.remove(name)
                    parent.remove(out.name, expected=expected)
                except (OSError, ValueError):
                    pass
            raise


def _roles(values: list[str]) -> dict[str, str]:
    result = {}
    for value in values:
        name, sep, path = value.partition("=")
        if not sep or not path or not _ROLE.fullmatch(name) or name in result:
            raise ValueError("Use unique character_id=relative_stem.wav dialogue options")
        result[name] = path
    if not 1 <= len(result) <= 8:
        raise ValueError("Provide 1–8 role-aligned dialogue stems")
    return result


def _run(args: argparse.Namespace) -> int:
    try:
        out = _output_path(args.out_dir)
        if args.command == "ingest-audio":
            with directory_session(args.input_root) as root:
                rate, samples = _read_pcm(root, args.wav, _MAX_INPUT_FLOATS)
            path = "anime_timing_grid.json"
            data = analyze_timing(samples, rate)
            _publish(out, {path: _dump(data)})
        else:
            with directory_session(args.input_root) as root:
                rate, samples = _read_pcm(root, args.bgm, _MAX_INPUT_FLOATS)
                remaining = _MAX_INPUT_FLOATS - samples.size
                stems = {}
                for role, filename in _roles(args.dialogue).items():
                    found_rate, stem = _read_pcm(root, filename, remaining)
                    if found_rate != rate:
                        raise ValueError("Every dialogue stem must match the BGM sample clock")
                    stems[role] = stem
                    remaining -= stem.size
            audio, manifest = mix_dialogue(samples, stems, rate, args.duck_db)
            path = "dialogue_mix_manifest.json"
            _publish(out, {"dialogue.ass": _ASS.encode("utf-8"), "dialogue.vtt": b"WEBVTT\n\n",
                           path: _dump(manifest)}, audio=audio, rate=rate)
    except (ValueError, OSError, wave.Error, EOFError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps({"manifest": str(out / path)}, ensure_ascii=False))
    return 0


def configure_anime_audio(sub, shared):
    timing = sub.add_parser("ingest-audio", parents=[shared], help="Publish a local reference WAV's 24 fps timing grid")
    timing.add_argument("wav", help="Relative PCM WAV path inside --input-root")
    dialogue = sub.add_parser("mix-dialogue", parents=[shared], help="Publish a side-chain dialogue master and mouth tracks")
    dialogue.add_argument("bgm", help="Relative background PCM WAV path inside --input-root")
    dialogue.add_argument("--dialogue", action="append", required=True,
                          help="character_id=relative_stem.wav (repeat; scene-aligned from sample zero)")
    dialogue.add_argument("--duck-db", type=float, default=7.5)
    for parser in (timing, dialogue):
        parser.add_argument("--input-root", required=True, help="Existing local media directory")
        parser.add_argument("--out-dir", required=True, help="New result folder with an existing parent")
        parser.set_defaults(func=_run)
