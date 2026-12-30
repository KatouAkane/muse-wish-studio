"""Own the I/O boundary for offline Wave 1 anime audio commands."""
from __future__ import annotations

import argparse
import hashlib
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


_EDIT_STEMS = {"A1_BGM_Ducked": "A1_BGM_Ducked.wav", "A2_Dialogue": "A2_Dialogue.wav"}
_EDIT_MANIFEST = "dialogue_stems_manifest.json"
_D_MANIFEST = "dialogue_mix_manifest.json"
_TIMELINE = "dialogue_timeline.json"


def _write_wav_leaf(root, name: str, samples: np.ndarray, rate: int) -> None:
    def write(fh):
        with wave.open(fh, "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframesraw(samples.tobytes(order="C"))
    write_session_file(root, name, write)


def _wav_digest(root, name: str) -> str:
    with open_session_file(root, name, max_bytes=_MAX_WAV_BYTES) as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def _publish(out: Path, texts: dict[str, bytes], *, audio: np.ndarray | None = None, rate: int = 0,
             editable: dict[str, np.ndarray] | None = None):
    with directory_session(out.parent) as parent:
        expected = None
        written = []
        try:
            with parent.new_directory(out.name) as dest:
                expected = dest.identity
                if audio is not None:
                    _write_wav_leaf(dest, "mixed_master.wav", audio, rate)
                    written.append("mixed_master.wav")
                if editable is not None:
                    if (audio is None or editable.keys() != _EDIT_STEMS.keys()
                            or any(x.shape != audio.shape or x.dtype != np.dtype("<i2")
                                   for x in editable.values())):
                        raise ValueError("Editable stems do not share the master PCM clock")
                    stem_assets = {}
                    for bus, name in _EDIT_STEMS.items():
                        _write_wav_leaf(dest, name, editable[bus], rate)
                        written.append(name)
                        stem_assets[bus] = {"wav": name, "sha256": _wav_digest(dest, name)}
                    sidecar = {"schema_version": "1.0", "stage": "pre_master",
                               "sample_rate_hz": rate, "channels": 2, "start_sample": 0,
                               "sample_frames": len(audio),
                               "sample_format": "s16le", "dialogue_manifest_sha256":
                                   hashlib.sha256(texts[_D_MANIFEST]).hexdigest(),
                               "reference_master": {"wav": "mixed_master.wav", "sha256":
                                   _wav_digest(dest, "mixed_master.wav")},
                               "tracks": stem_assets}
                    write_session_file(dest, _EDIT_MANIFEST, lambda fh: fh.write(_dump(sidecar)))
                    written.append(_EDIT_MANIFEST)
                # Wire D is inserted last, after its existing assets and opt-in sidecars.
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


def _read_json(root, rel: str) -> tuple[object, str]:
    if not rel.lower().endswith(".json"):
        raise ValueError("Use relative .json input paths")

    def pairs(values):
        out = {}
        for name, value in values:
            if name in out:
                raise ValueError("Duplicate JSON key")
            out[name] = value
        return out

    def bad_constant(_):
        raise ValueError("Non-finite JSON number")

    cap = 256 * 1024
    with open_session_file(root, rel, max_bytes=cap) as fh:
        raw = fh.read(cap + 1)
    if len(raw) > cap:
        raise ValueError("JSON input exceeds the scene metadata budget")
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=bad_constant)
    return value, hashlib.sha256(raw).hexdigest()


def _edit_buses(bgm: np.ndarray, aligned: dict[str, np.ndarray], rate: int, depth: float) -> dict:
    from .anime_dialogue import duck_gain
    from .anime_loudness import pcm16

    gain = duck_gain(len(bgm), rate, list(aligned.values()), depth)
    if bgm.shape[1] == 1:
        bgm = np.repeat(bgm, 2, axis=1)
    dialogue = np.zeros_like(bgm)
    for role in sorted(aligned):
        dialogue += aligned[role]
    return {"A1_BGM_Ducked": pcm16(bgm * gain[:, None]), "A2_Dialogue": pcm16(dialogue)}


def _run_scripted(args: argparse.Namespace) -> int:
    from . import dialogue_subtitles as subtitles
    from . import dialogue_timeline as timeline

    try:
        out = _output_path(args.out_dir)
        with directory_session(args.input_root) as root:
            rate, bgm = _read_pcm(root, args.bgm, _MAX_INPUT_FLOATS)
            samples = len(bgm)
            frames = timeline.picture_frames(samples, rate)
            grid, grid_sha = _read_json(root, args.timing_grid)
            scene, scene_sha = _read_json(root, args.script)
            anchors = timeline.parse_timing_grid(grid, samples, rate)
            script = timeline.parse_script(scene, frames)
            remaining = _MAX_INPUT_FLOATS - bgm.size
            roles = script.visible_cast
            if args.edit_stems:
                # Reserve two stereo output buses as well as all aligned roles.
                remaining -= 4 * samples
            room_for_clips = remaining - 2 * samples * len(roles)
            if room_for_clips <= 0:
                raise ValueError("Aligned dialogue sample budget exceeded; split the episode into scenes")
            clips = {}
            for line in script.lines:
                if line.wav not in clips:
                    clip_rate, clip = _read_pcm(root, line.wav, room_for_clips)
                    if clip_rate != rate:
                        raise ValueError("Every dialogue clip must match the BGM sample clock")
                    room_for_clips -= clip.size
                    remaining -= clip.size
                    clips[line.wav] = clip
        cues = timeline.plan(script, anchors, {k: len(v) for k, v in clips.items()}, samples, rate)
        aligned = timeline.align(cues, clips, samples, remaining, visible_cast=script.visible_cast)
        ass, vtt = subtitles.render(cues, rate)
        audio, manifest = mix_dialogue(bgm, aligned, rate, args.duck_db)
        editable = _edit_buses(bgm, aligned, rate, args.duck_db) if args.edit_stems else None
        timing_receipt = timeline.receipt(cues, samples, rate)
        timing_receipt.update(timing_grid_sha256=grid_sha, script_sha256=scene_sha)
        _publish(out, {"dialogue.ass": ass, "dialogue.vtt": vtt,
                       _TIMELINE: _dump(timing_receipt),
                       _D_MANIFEST: _dump(manifest)}, audio=audio, rate=rate, editable=editable)
    except (ValueError, OSError, wave.Error, EOFError, RecursionError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    reply = {"manifest": str(out / _D_MANIFEST), "timeline": str(out / _TIMELINE)}
    if args.edit_stems:
        reply["editable_stems"] = str(out / _EDIT_MANIFEST)
    print(json.dumps(reply, ensure_ascii=False))
    return 0


def configure_anime_audio(sub, shared):
    timing = sub.add_parser("ingest-audio", parents=[shared], help="Publish a local reference WAV's 24 fps timing grid")
    timing.add_argument("wav", help="Relative PCM WAV path inside --input-root")
    dialogue = sub.add_parser("mix-dialogue", parents=[shared], help="Publish a side-chain dialogue master and mouth tracks")
    dialogue.add_argument("bgm", help="Relative background PCM WAV path inside --input-root")
    dialogue.add_argument("--dialogue", action="append", required=True,
                          help="character_id=relative_stem.wav (repeat; scene-aligned from sample zero)")
    dialogue.add_argument("--duck-db", type=float, default=7.5)
    scripted = sub.add_parser("mix-dialogue-scripted", parents=[shared],
                              help="Schedule local dialogue clips and publish bilingual ASS/VTT")
    scripted.add_argument("bgm", help="Relative background PCM WAV path inside --input-root")
    scripted.add_argument("--timing-grid", required=True, help="Relative v1.0 anime_timing_grid.json")
    scripted.add_argument("--script", required=True, help="Relative v1.0 dialogue script JSON")
    scripted.add_argument("--duck-db", type=float, default=7.5)
    scripted.add_argument("--edit-stems", action="store_true", help="Emit two aligned pre-master editable stems")
    for parser in (timing, dialogue, scripted):
        parser.add_argument("--input-root", required=True, help="Existing local media directory")
        parser.add_argument("--out-dir", required=True, help="New result folder with an existing parent")
        parser.set_defaults(func=_run)
    scripted.set_defaults(func=_run_scripted)
