"""Validated voice cards and full-length, sample-aligned Flow v2 dialogue buses."""
from __future__ import annotations

import hashlib
import io
import re
import wave

import numpy as np

from . import dialogue_timeline as timeline
from .anime_audio_cli import _dump, _output_path, _publish, _read_pcm
from .anime_dialogue import mouth_track
from .anime_loudness import pcm16
from .anime_timing import FPS
from .safe_fs import directory_session

_TRACKS = ("A2a_Dialogue", "A2b_Dialogue")
_FIELDS = set("character_id engine voice_ref_sha256 lang pitch_shift_semitones speaking_rate rights_tier".split())
_RIGHTS = ("owned", "licensed_commercial", "CC0-1.0", "MIT", "Apache-2.0")
_MAX_FRAMES = 90 * FPS


def register_voice_card(card: dict) -> dict:
    """Validate metadata only. A reference digest identifies the source, not synthesized lines."""
    timeline._closed(card, _FIELDS, "voice card")
    timeline._id(card["character_id"], "character_id")
    digest, lang = card["voice_ref_sha256"], card["lang"]
    if (card["engine"] not in ("cosyvoice_2", "qwen3_tts") or card["rights_tier"] not in _RIGHTS
            or type(digest) is not str or not re.fullmatch("[a-fA-F0-9]{64}", digest)
            or type(lang) is not str or not re.fullmatch("[a-z]{2,3}(-[A-Za-z]{2,4})?", lang)
            or not timeline._number(card["pitch_shift_semitones"], -12, 12)
            or not timeline._number(card["speaking_rate"], .5, 2)):
        raise ValueError("Invalid voice engine, reference, language, controls or rights")
    return {**card, "voice_ref_sha256": digest.lower()}


def register_voice_bank(cards: list) -> dict:
    if type(cards) is not list or not 1 <= len(cards) <= timeline.MAX_ROLES:
        raise ValueError("Expected 1–8 voice cards")
    checked = [register_voice_card(card) for card in cards]
    if len({card["character_id"].casefold() for card in checked}) != len(cards):
        raise ValueError("Duplicate voice card")
    return {card["character_id"]: card for card in checked}


def _frames(ms, total):
    if type(ms) is not int or not 0 <= ms <= total * 1000 // FPS:
        raise ValueError("Invalid J/L offset")
    return (ms * FPS + 500) // 1000


def _route(cuts, script, frames, rate, root):
    """Each speaking cut owns one line. Offset intervals on a bus must be disjoint."""
    if type(cuts) is not list or not 1 <= len(cuts) <= timeline.MAX_LINES:
        raise ValueError("Invalid cut count")
    lines = {line.line_id: line for line in script.lines}
    cursor = 0
    last_end = [0, 0]
    speakers, offsets, cues = {}, {}, []
    role_end = {}
    seen = set()
    for cut in cuts:
        if (type(cut) is not dict or not {"cut_id", "start_frame", "duration_frames"} <= cut.keys()
                or cut.keys() - {"cut_id", "start_frame", "end_frame", "duration_frames", "line_id",
                                 "audio_lead_ms", "audio_tail_ms"}):
            raise ValueError("Invalid Flow cut fields")
        cid = timeline._id(cut["cut_id"], "cut_id")
        start, length = cut["start_frame"], cut["duration_frames"]
        if (cid.casefold() in seen or type(start) is not int or start != cursor
                or type(length) is not int or not 1 <= length <= frames - start):
            raise ValueError("Cuts must be unique and contiguous")
        seen.add(cid.casefold())
        cursor += length
        if type(cut.get("end_frame", cursor)) is not int or cut.get("end_frame", cursor) != cursor:
            raise ValueError("Inconsistent Flow cut end")
        lead, tail = cut.get("audio_lead_ms", 0), cut.get("audio_tail_ms", 0)
        left, right = start - _frames(lead, frames), cursor + _frames(tail, frames)
        if left < 0 or right > frames:
            raise ValueError("J/L offset outside scene")
        line_id = cut.get("line_id", cid)
        if line_id is None:
            if lead or tail:
                raise ValueError("Silent cuts cannot have audio offsets")
            continue
        line = lines.pop(timeline._id(line_id, "line_id"), None)
        if line is None:
            raise ValueError("Missing or repeated dialogue line")
        role = line.character_id
        preferred = speakers.setdefault(role, len(speakers) % 2)
        bus = preferred if last_end[preferred] <= left else 1 - preferred
        if last_end[bus] > left:
            raise ValueError("J/L overlap requires more than two tracks")
        last_end[bus] = right
        first = max(line.earliest_frame, left)
        if first > line.latest_frame or first >= right:
            raise ValueError("Line window outside cut")
        begin = timeline._frame_sample(first, rate)
        limit = timeline._frame_sample(right, rate)
        clip_rate, clip = _read_pcm(root, line.wav, (limit - begin) * 2)
        end = begin + len(clip)
        if (clip_rate != rate or end > limit or len(clip) < rate // 100
                or begin < role_end.get(role, 0)):
            raise ValueError("Dialogue sample clock, length or speaker overlap invalid")
        role_end[role] = end
        # Smooth both boundaries, including non-zero starts and abrupt PCM tails.
        n = min(round(rate * .005), len(clip) // 2)
        ramp = np.sin(np.linspace(0, np.pi / 2, n)) ** 2
        clip[:n] *= ramp[:, None]
        clip[-n:] *= ramp[::-1, None]
        cue = timeline.Cue(line, begin, end, "cut")
        cues.append((cue, bus, clip))
        offsets[cid] = dict(audio_lead_ms=lead, audio_tail_ms=tail, dialogue_track=_TRACKS[bus])
    if cursor != frames or lines:
        raise ValueError("Incomplete scene or unrouted lines")
    return cues, offsets


def _wav(pcm, rate):
    stream = io.BytesIO()
    with wave.open(stream, "wb") as wav:
        wav.setparams((2, 2, rate, len(pcm), "NONE", "not compressed"))
        wav.writeframes(pcm.tobytes())
    return stream.getvalue()


def _flow_spec(base, frames, tracks, offsets):
    timeline._closed(base, {"animatic_manifest_sha256", "tracks"}, "Flow base")
    other = timeline._closed(base["tracks"], {"V1_BG", "V2_Char", "V3_FX", "A1_BGM_Ducked"}, "tracks")
    digests = [base["animatic_manifest_sha256"]]
    names = {entry["path"].casefold() for entry in tracks.values()}
    for role, ext in zip(("V1_BG", "V2_Char", "V3_FX", "A1_BGM_Ducked"),
                         (".mp4", ".mov", ".mov", ".wav"), strict=True):
        row = timeline._closed(other[role], {"path", "sha256"}, "track")
        name = row["path"]
        if (type(name) is not str or not name.lower().endswith(ext) or name.casefold() in names
                or not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,127}", name)):
            raise ValueError("Expected distinct staged Flow media basenames")
        names.add(name.casefold())
        digests.append(row["sha256"])
    if any(type(d) is not str or not re.fullmatch("[0-9a-f]{64}", d) for d in digests):
        raise ValueError("Invalid Flow digest")
    return dict(schema_version="flow-fcpxml-local/2", animatic_manifest_sha256=digests[0],
                fps=FPS, duration_frames=frames, stem_stage="pre_master",
                tracks={**other, **tracks}, cut_audio_offsets=offsets)


def export_flow_v2_dialogue_bridge(*, input_root, out_dir, cards, script, cuts, duration_frames,
                                   sample_rate_hz=48000, flow_base=None) -> dict:
    frames, rate = duration_frames, sample_rate_hz
    if (type(frames) is not int or not 1 <= frames <= _MAX_FRAMES
            or type(rate) is not int or rate not in (44100, 48000)):
        raise ValueError("Expected 1–2160 frames at 44.1 or 48 kHz")
    out = _output_path(out_dir)
    bank = register_voice_bank(cards)
    scene = timeline.parse_script(script, frames)
    if not set(scene.visible_cast) <= bank.keys():
        raise ValueError("Unregistered character")
    samples = timeline._frame_sample(frames, rate)
    with directory_session(input_root) as root:
        cues, offsets = _route(cuts, scene, frames, rate, root)
    buses = [np.zeros((samples, 2), np.float32) for _ in _TRACKS]
    for cue, bus, clip in cues:
        buses[bus][cue.start:cue.end] = clip
    # A single gain preserves inter-track balance, even when summing both tracks.
    peak = float(np.max(np.abs(buses[0]) + np.abs(buses[1])))
    gain = .98 / max(.98, peak)
    files, tracks = {}, {}
    for track, audio in zip(_TRACKS, buses, strict=True):
        name = track + ".wav"
        pcm = pcm16(audio * gain)
        if not np.any(pcm):
            raise ValueError("Flow v2 requires two audible dialogue tracks")
        files[name] = _wav(pcm, rate)
        tracks[track] = dict(path=name, sha256=hashlib.sha256(files[name]).hexdigest())
    if files["A2a_Dialogue.wav"] == files["A2b_Dialogue.wav"]:
        raise ValueError("Flow v2 requires independent dialogue tracks")
    if flow_base is not None:
        files["flow_tracks.json"] = _dump(_flow_spec(flow_base, frames, tracks, offsets))
    mouths = {}
    actor = np.zeros_like(buses[0])
    for role in scene.visible_cast:
        actor.fill(0)
        for cue, _, clip in cues:
            if cue.line.character_id == role:
                quantized = pcm16(clip * gain)
                if not np.any(quantized):
                    raise ValueError("Silent dialogue clip")
                actor[cue.start:cue.end] = quantized.astype(np.float32) / 32768
        # 44.1 kHz odd-frame scenes end on a fractional sample; don't add a phantom frame.
        mouths[role] = mouth_track(actor, rate, samples)[:frames]
    manifest = dict(schema_version="musewish-dialogue-bridge/1", target="flow-fcpxml-local/2",
                    fps=FPS, duration_frames=frames, sample_rate_hz=rate, sample_frames=samples,
                    channels=2, gain=gain, tracks=tracks, cut_audio_offsets=offsets,
                    mouth_track_24fps=mouths, cues=[
                        dict(line_id=c.line.line_id, character_id=c.line.character_id,
                             start_sample=c.start, end_sample=c.end, dialogue_track=_TRACKS[b])
                        for c, b, _ in cues])
    files["cut_audio_offsets.json"] = _dump(offsets)
    files["mouth_track_24fps.json"] = _dump(mouths)
    files["dialogue_bridge.json"] = _dump(manifest)
    _publish(out, files)
    return manifest
