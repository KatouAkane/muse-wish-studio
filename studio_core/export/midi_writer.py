"""Native SMF Format 1 Multi-Track `.mid` Binary Encoder (100% MIT Clean-Room).

Writes industry-standard Standard MIDI File (Format 1, `480` PPQ) directly from `WishBlueprint`:
- Track 0: Conductor track (Song Title, Time Signature, Tempo `0xFF 0x51`, Key Signature, Section Markers)
- Track 1: Lead Vocal / Melody (Channel 0 + synced UTF-8 `0xFF 0x05` Lyric Meta events)
- Track 2: Smooth Voice-Led Chords (Channel 1)
- Track 3: Groove Bassline (Channel 2)
- Track 4: Arpeggio & Shimmer Layer (Channel 3)
- Track 5: General MIDI Drum Kit (Channel 9 — Kick 36, Rim 37, Snare 38, Clap 39, Closed Hat 42, Tom 45, Open Hat 46, Crash 49)
"""

from __future__ import annotations

import struct
from pathlib import Path

from ..instrument_catalog import DRUM_KIT_IDS, GM_DRUM_NOTE_MAP, GM_PROGRAM_BY_INSTRUMENT
from ..models import MAX_DYNAMIC_TRACKS, TrackMixSpec, WishBlueprint, infer_track_role
from ..safe_fs import assert_safe_root_dir, safe_write_bytes_atomic
from ..wish_composer import transpose_note_name

TICKS_PER_BEAT = 480

VLQ_MAX_VALUE = 0x0FFFFFFF

KEY_SIGNATURE_MAJOR_SF_MAP: dict[str, int] = {
    "C": 0, "G": 1, "D": 2, "A": 3, "E": 4, "B": 5, "F#": 6, "C#": 7,
    "F": -1, "Bb": -2, "Eb": -3, "Ab": -4, "Db": -5, "Gb": -6, "Cb": -7,
}

KEY_SIGNATURE_MINOR_SF_MAP: dict[str, int] = {
    "A": 0, "E": 1, "B": 2, "F#": 3, "C#": 4, "G#": 5, "D#": 6, "A#": 7,
    "D": -1, "G": -2, "C": -3, "F": -4, "Bb": -5, "Eb": -6, "Ab": -7,
    # Common enharmonic aliases for minor keys
    "Db": 4, "Gb": 3, "Cb": 2,
}

# Dorian mode shares the key signature of the major scale one whole step below its tonic
# (e.g. D Dorian = C major = 0 accidentals; E Dorian = D major = +2 sharps; G Dorian = F major = -1 flat).
KEY_SIGNATURE_DORIAN_SF_MAP: dict[str, int] = {
    "D": 0, "A": 1, "E": 2, "B": 3, "F#": 4, "C#": 5, "G#": 6, "D#": 7,
    "G": -1, "C": -2, "F": -3, "Bb": -4, "Eb": -5, "Ab": -6, "Db": -7,
    # Enharmonic aliases within SMF [-7, +7] accidental range
    "Gb": 4, "A#": -4, "Cb": 3,
}

# Backward-compatible alias for major key signatures
KEY_SIGNATURE_SF_MAP: dict[str, int] = KEY_SIGNATURE_MAJOR_SF_MAP


def compute_key_signature_sf(key_root: str, scale_mode: str) -> tuple[int, int]:
    """Returns SMF Meta 0x59 `(sf, mi)` matching the scale mode's actual accidental set (`mi`: 0=major, 1=minor)."""
    mode = (scale_mode or "major").lower()
    if mode == "dorian":
        return KEY_SIGNATURE_DORIAN_SF_MAP.get(key_root, 0), 1
    if "minor" in mode:
        return KEY_SIGNATURE_MINOR_SF_MAP.get(key_root, 0), 1
    return KEY_SIGNATURE_MAJOR_SF_MAP.get(key_root, 0), 0


def encode_vlq(value: int) -> bytes:
    """Encodes a non-negative SMF integer (`0 <= value <= 0x0FFFFFFF`) into 1..4 VLQ bytes."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"SMF VLQ value must be an integer, got {type(value).__name__}.")
    if value < 0 or value > VLQ_MAX_VALUE:
        raise ValueError(f"SMF VLQ value {value} out of valid 4-byte SMF range [0, {VLQ_MAX_VALUE}].")
    v = value
    out = [v & 0x7F]
    v >>= 7
    while v > 0:
        out.append((v & 0x7F) | 0x80)
        v >>= 7
    out.reverse()
    return bytes(out)


def decode_vlq(buf: bytes, offset: int = 0) -> tuple[int, int]:
    """Decodes a 1..4 byte SMF Variable-Length Quantity starting at `offset`, returning `(value, next_offset)`."""
    if offset < 0 or offset >= len(buf):
        raise ValueError(f"SMF VLQ offset {offset} out of bounds for buffer of length {len(buf)}.")
    val = 0
    idx = offset
    bytes_read = 0
    while idx < len(buf):
        b = buf[idx]
        idx += 1
        bytes_read += 1
        if bytes_read > 4:
            raise ValueError("Malformed SMF VLQ: exceeds 4-byte maximum (0x0FFFFFFF).")
        val = (val << 7) | (b & 0x7F)
        if (b & 0x80) == 0:
            if val > VLQ_MAX_VALUE:
                raise ValueError(f"Malformed SMF VLQ: value {val} exceeds 0x0FFFFFFF.")
            return val, idx
    raise ValueError("Malformed SMF VLQ: unexpected end of buffer before terminating byte.")


def _meta_event(meta_type: int, payload: bytes) -> bytes:
    return bytes([0xFF, meta_type & 0x7F]) + encode_vlq(len(payload)) + payload


def _pack_track_chunk(events: list[tuple[int, int, bytes]]) -> bytes:
    """Sorts absolute-tick events `(tick, priority, raw_bytes)`, converts to delta ticks, and wraps `MTrk`."""
    sorted_ev = sorted(events, key=lambda x: (max(0, x[0]), x[1]))
    body = bytearray()
    prev_tick = 0
    for abs_tick, _, raw in sorted_ev:
        t = max(prev_tick, int(abs_tick))
        delta = t - prev_tick
        body.extend(encode_vlq(delta))
        body.extend(raw)
        prev_tick = t

    # Mandatory End-of-Track Meta Event
    body.extend(b"\x00\xff\x2f\x00")
    return b"MTrk" + struct.pack(">I", len(body)) + bytes(body)


def _lookup_instrument_program(blueprint: WishBlueprint, track_name: str, fallback_prog: int) -> int:
    for t in blueprint.tracks_mix:
        if t.name == track_name:
            return GM_PROGRAM_BY_INSTRUMENT.get(t.instrument, fallback_prog)
    return fallback_prog


def build_blueprint_midi_bytes(
    blueprint: WishBlueprint,
    ticks_per_beat: int = TICKS_PER_BEAT,
    swing_ratio: float = 0.04,
) -> bytes:
    """Encodes a `WishBlueprint` into complete SMF Format 1 `.mid` binary bytes."""
    tpb = max(96, int(ticks_per_beat))
    bpm = max(40, min(240, int(blueprint.bpm)))
    us_per_beat = int(round(60_000_000 / bpm))
    beats_per_bar = blueprint.beats_per_bar()
    numerator, denom = map(int, blueprint.time_sig.split("/"))
    dd_pow = denom.bit_length() - 1
    click_clocks = 36 if blueprint.time_sig == "6/8" else 24

    # Track 0: Conductor (Title, TimeSig, Tempo, KeySig, Section Markers)
    conductor_events: list[tuple[int, int, bytes]] = [
        (0, 1, _meta_event(0x03, blueprint.title.encode("utf-8"))),
        (0, 1, _meta_event(0x58, bytes([numerator, dd_pow, click_clocks, 8]))),
        (0, 1, _meta_event(0x51, bytes([(us_per_beat >> 16) & 0xFF, (us_per_beat >> 8) & 0xFF, us_per_beat & 0xFF]))),
    ]
    sf_sharps, is_minor = compute_key_signature_sf(blueprint.key_root, blueprint.scale_mode)
    conductor_events.append((0, 1, _meta_event(0x59, struct.pack(">bb", sf_sharps, is_minor))))
    if (blueprint.scale_mode or "major").lower() not in ("major", "minor"):
        conductor_events.append(
            (0, 1, _meta_event(0x01, f"Mode: {blueprint.key_root} {blueprint.scale_mode}".encode("utf-8")))
        )

    # Track 1..5 event lists
    lead_events: list[tuple[int, int, bytes]] = [
        (0, 1, _meta_event(0x03, b"Lead Vocal & Melody")),
        (0, 1, bytes([0xC0 | 0, _lookup_instrument_program(blueprint, "vocal", 53)])),
    ]
    chord_events: list[tuple[int, int, bytes]] = [
        (0, 1, _meta_event(0x03, b"Chords Voicing")),
        (0, 1, bytes([0xC0 | 1, _lookup_instrument_program(blueprint, "chords", 4)])),
    ]
    bass_events: list[tuple[int, int, bytes]] = [
        (0, 1, _meta_event(0x03, b"Bass Groove")),
        (0, 1, bytes([0xC0 | 2, _lookup_instrument_program(blueprint, "bass", 36)])),
    ]
    arp_events: list[tuple[int, int, bytes]] = [
        (0, 1, _meta_event(0x03, b"Arp & Texture")),
        (0, 1, bytes([0xC0 | 3, _lookup_instrument_program(blueprint, "arp", 8)])),
    ]
    drum_events: list[tuple[int, int, bytes]] = [
        (0, 1, _meta_event(0x03, b"GM Drums")),
    ]

    # Extra dynamic tracks (Tracks 6..N, mapped across channels 4..8, 10..15 or Ch 9 for auxiliary percussion)
    canonical_set = {"vocal", "chords", "bass", "drums", "arp"}
    extra_tracks: list[tuple[TrackMixSpec, int, list[tuple[int, int, bytes]]]] = []
    avail_channels = [4, 5, 6, 7, 8, 10, 11, 12, 13, 14, 15]
    mel_ch_idx = 0
    for tr in (blueprint.tracks_mix or [])[:MAX_DYNAMIC_TRACKS]:
        if tr.name in canonical_set:
            continue
        role = infer_track_role(tr.name, tr.role)
        is_perc = (tr.instrument in DRUM_KIT_IDS) or (role in ("drums", "perc"))
        if is_perc:
            ch = 9
            ev_list = [(0, 1, _meta_event(0x03, (tr.label or tr.name).encode("utf-8")))]
        else:
            ch = avail_channels[mel_ch_idx % len(avail_channels)]
            mel_ch_idx += 1
            prog = GM_PROGRAM_BY_INSTRUMENT.get(tr.instrument, 48 if role == "pad" else 0)
            ev_list = [
                (0, 1, _meta_event(0x03, (tr.label or tr.name).encode("utf-8"))),
                (0, 1, bytes([0xC0 | ch, prog & 0x7F])),
            ]
        extra_tracks.append((tr, ch, ev_list))

    def _add_note(target: list[tuple[int, int, bytes]], ch: int, beat_start: float, dur_beats: float, pitch: int, vel: int) -> None:
        t0 = max(0, int(round(beat_start * tpb)))
        t1 = max(t0 + 12, int(round((beat_start + max(0.05, dur_beats)) * tpb)))
        p = max(0, min(127, int(pitch)))
        v = max(1, min(127, int(vel)))
        target.append((t0, 3, bytes([0x90 | (ch & 0x0F), p, v])))
        target.append((t1, 0, bytes([0x80 | (ch & 0x0F), p, 0])))

    sec_beat_offset = 0.0
    prev_key_offset = 0
    for sec in blueprint.sections:
        sec_tick = int(round(sec_beat_offset * tpb))
        conductor_events.append((sec_tick, 1, _meta_event(0x06, f"{sec.kind}: {sec.label}".encode("utf-8"))))

        sec_key_off = int(getattr(sec, "key_offset_semitones", 0))
        if sec_key_off != prev_key_offset:
            eff_root = transpose_note_name(blueprint.key_root, sec_key_off)
            mod_sf, mod_mi = compute_key_signature_sf(eff_root, blueprint.scale_mode)
            conductor_events.append((sec_tick, 1, _meta_event(0x59, struct.pack(">bb", mod_sf, mod_mi))))
            prev_key_offset = sec_key_off

        # Lead notes & synced Lyric tokens
        for mn in sec.melody_notes:
            _add_note(
                lead_events,
                ch=0,
                beat_start=sec_beat_offset + float(mn.get("beat", 0.0)),
                dur_beats=float(mn.get("duration", 0.5)),
                pitch=int(mn.get("pitch", 64)),
                vel=int(mn.get("velocity", 92)),
            )
        for tok in sec.lyric_tokens:
            tok_tick = max(0, int(round((sec_beat_offset + float(tok.beat_start)) * tpb)))
            lead_events.append((tok_tick, 2, _meta_event(0x05, tok.text.encode("utf-8"))))

        # Chords
        for ch_obj in sec.chords:
            c_beat = sec_beat_offset + float(ch_obj.get("beat", 0.0))
            c_dur = float(ch_obj.get("duration", beats_per_bar)) * 0.96
            c_vel = int(72 + sec.energy * 22)
            for vp in ch_obj.get("midi_voicing", [60, 64, 67, 71]):
                _add_note(chord_events, ch=1, beat_start=c_beat, dur_beats=c_dur, pitch=int(vp), vel=c_vel)

        # Bass
        for bn in sec.bass_notes:
            _add_note(
                bass_events,
                ch=2,
                beat_start=sec_beat_offset + float(bn.get("beat", 0.0)),
                dur_beats=float(bn.get("duration", 0.5)),
                pitch=int(bn.get("pitch", 40)),
                vel=int(bn.get("velocity", 94)),
            )

        # Arp
        for an in sec.arp_notes:
            _add_note(
                arp_events,
                ch=3,
                beat_start=sec_beat_offset + float(an.get("beat", 0.0)),
                dur_beats=float(an.get("duration", 0.25)),
                pitch=int(an.get("pitch", 72)),
                vel=int(an.get("velocity", 68)),
            )

        # Drums (Channel 9) + Final-Bar Section Drum Fill
        drum_vel_base = int(82 + sec.energy * 26)
        for bar_i in range(sec.bars):
            use_fill = (
                bar_i == sec.bars - 1
                and getattr(sec, "has_drum_fill", True)
                and bool(getattr(sec, "drum_fill_grid", None))
            )
            active_grid = sec.drum_fill_grid if use_fill else sec.drum_grid
            for step_i in range(beats_per_bar * 4):
                swing_shift = (swing_ratio * 0.25) if (step_i % 2 == 1) else 0.0
                abs_beat = sec_beat_offset + bar_i * beats_per_bar + step_i * 0.25 + swing_shift
                for lane, gm_note in GM_DRUM_NOTE_MAP.items():
                    pattern = active_grid.get(lane, ())
                    if step_i < len(pattern) and pattern[step_i]:
                        lane_vel = drum_vel_base if lane in ("kick", "snare") else max(54, drum_vel_base - 18)
                        _add_note(drum_events, ch=9, beat_start=abs_beat, dur_beats=0.20, pitch=gm_note, vel=lane_vel)

        # Auxiliary / Dynamic Tracks
        sec_tnotes = getattr(sec, "track_notes", {}) or {}
        for tr_spec, ch, ev_list in extra_tracks:
            if tr_spec.active_sections and (sec.id not in tr_spec.active_sections and sec.kind not in tr_spec.active_sections):
                continue
            for tn in sec_tnotes.get(tr_spec.name, []):
                lane = tn.get("lane")
                pitch = GM_DRUM_NOTE_MAP.get(str(lane), int(tn.get("pitch", 60))) if ch == 9 else int(tn.get("pitch", 60))
                _add_note(
                    ev_list,
                    ch=ch,
                    beat_start=sec_beat_offset + float(tn.get("beat", 0.0)),
                    dur_beats=float(tn.get("duration", 0.4)),
                    pitch=pitch,
                    vel=int(tn.get("velocity", 80)),
                )

        sec_beat_offset += float(sec.bars * beats_per_bar)

    track_chunks = [
        _pack_track_chunk(conductor_events),
        _pack_track_chunk(lead_events),
        _pack_track_chunk(chord_events),
        _pack_track_chunk(bass_events),
        _pack_track_chunk(arp_events),
        _pack_track_chunk(drum_events),
        *[_pack_track_chunk(ev_list) for _, _, ev_list in extra_tracks],
    ]
    header = b"MThd" + struct.pack(">IHHH", 6, 1, len(track_chunks), tpb)
    return header + b"".join(track_chunks)


def write_blueprint_midi(
    blueprint: WishBlueprint,
    output_midi_path: str | Path,
    ticks_per_beat: int = TICKS_PER_BEAT,
    swing_ratio: float = 0.04,
) -> Path:
    """Writes SMF Format 1 `.mid` file to disk through a verified atomic handle and returns its `Path`."""
    target = Path(output_midi_path)
    assert_safe_root_dir(target.parent, allow_missing=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    raw = build_blueprint_midi_bytes(blueprint, ticks_per_beat=ticks_per_beat, swing_ratio=swing_ratio)
    return safe_write_bytes_atomic(target.parent, target.name, raw)
