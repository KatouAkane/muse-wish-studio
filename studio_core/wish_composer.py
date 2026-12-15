"""White-Box `LEGO Pipeline` Composer, Smooth Voice Leading & `MusePattern` Mini-DSL (MIT Clean-Room).

Absorbs top open-source AI-DAW paradigms cleanly from scratch:
- `LEGO Pipeline` sequential context-aware track generation: Drums -> Bass -> Chords -> Melody & Arp
- `reroll_single_track`: re-generates any single track while locking the other four tracks
- `apply_local_rewish`: modifies ONLY the targeted section/line while preserving locked/untouched sections byte-for-byte
- `MusePattern` Mini-DSL: bidirectional numbered-jianpu text <-> MIDI note list converter (zero AGPL Strudel code)
- `Game Loop Mode`: turnaround cadence resolution for seamless zero-crossing game soundtrack loops
"""

from __future__ import annotations

import copy
import hashlib
import random
import re
from typing import Any

from .instrument_catalog import (
    DRUM_KIT_IDS,
    DRUM_LANES,
    GENRE_EXTRA_ENSEMBLE_TRACKS,
)
from .lyric_style_linter import lint_lyrics_lines
from .models import (
    MAX_DYNAMIC_TRACKS, SectionSpec, StyleDNA, TrackMixSpec, WishBlueprint,
    infer_track_role, quarter_beats_per_bar, strong_beats,
)
from .model_router import MultiModelRouter
from .pack_loader import PackRegistry
from .prosody_guard import (
    NOTE_TO_PC,
    SCALE_SEMITONES,
    auto_fix_section_prosody,
    evaluate_and_align_section,
    snap_pitch_to_scale,
)
from .wish_inputs import assign_lyrics, fit_lyric_melody, orchestrate_wish

PC_TO_NOTE = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]

CHORD_QUALITY_INTERVALS: dict[str, list[int]] = {
    "": [0, 4, 7],
    "m": [0, 3, 7],
    "7": [0, 4, 7, 10],
    "maj7": [0, 4, 7, 11],
    "maj9": [0, 4, 7, 11, 14],
    "m7": [0, 3, 7, 10],
    "m9": [0, 3, 7, 10, 14],
    "9": [0, 4, 7, 10, 14],
    "13": [0, 4, 7, 10, 21],
    "6": [0, 4, 7, 9],
    "m6": [0, 3, 7, 9],
    "add9": [0, 4, 7, 14],
    "sus4": [0, 5, 7],
    "7sus4": [0, 5, 7, 10],
    "9sus4": [0, 5, 7, 10, 14],
    "7alt": [0, 4, 8, 10],
    "6/9": [0,4,7,9,14], "m6/9": [0,3,7,9,14],
    "m11": [0,3,7,10,17], "madd9": [0,3,7,14],
    "dim7": [0, 3, 6, 9],
}


def parse_chord_symbol(symbol: str) -> tuple[int, list[int]]:
    """Parses a chord symbol like `Fmaj9`, `F#m7`, `Bbmaj7`, `C7sus4` into `(root_pc, intervals)`."""
    s = symbol.strip()
    m = re.match(r"^([A-G](?:#|b)?)(.*)$", s)
    if not m:
        return 0, [0, 4, 7]
    root_str, qual = m.group(1), m.group(2).split("/")[0].strip()
    if m.group(2) in CHORD_QUALITY_INTERVALS:
        qual = m.group(2)
    root_pc = NOTE_TO_PC.get(root_str, 0)
    intervals = CHORD_QUALITY_INTERVALS.get(qual)
    if intervals is None:
        if qual.startswith("m") and not qual.startswith("maj"):
            intervals = [0, 3, 7, 10]
        elif "7" in qual:
            intervals = [0, 4, 7, 10]
        else:
            intervals = [0, 4, 7]
    return root_pc, intervals


def transpose_note_name(note_name: str, semitones: int) -> str:
    if not semitones:
        return note_name
    pc = (NOTE_TO_PC.get(note_name, 0) + int(semitones)) % 12
    return PC_TO_NOTE[pc]


def transpose_chord_symbol(symbol: str, semitones: int) -> str:
    if not semitones:
        return symbol
    s = symbol.strip()
    m = re.match(r"^([A-G](?:#|b)?)(.*)$", s)
    if not m:
        return s
    new_root = transpose_note_name(m.group(1), semitones)
    rest = m.group(2)
    if "/" in rest:
        qual_part, bass_part = rest.split("/", 1)
        bm = re.match(r"^([A-G](?:#|b)?)(.*)$", bass_part.strip())
        if bm:
            rest = f"{qual_part}/{transpose_note_name(bm.group(1), semitones)}{bm.group(2)}"
    return f"{new_root}{rest}"


def build_smooth_chord_voicing(
    symbol: str,
    prev_voicing: list[int] | None = None,
    center_midi: int = 62,
) -> list[int]:
    """Computes a smooth 4-voice keyboard voicing (`52..76`) minimizing semitone movement from `prev_voicing`."""
    root_pc, intervals = parse_chord_symbol(symbol)
    if len(intervals)>4:
        intervals = [intervals[i] for i in (0,1,3,4)]
    pcs = [(root_pc + iv) % 12 for iv in intervals[:4]]
    while len(pcs) < 4:
        pcs.append((root_pc + intervals[len(pcs) % len(intervals)]) % 12)

    candidates: list[list[int]] = []
    for base_oct in (48, 60):
        raw = []
        for pc in pcs:
            pitch = base_oct + pc
            while pitch < 52:
                pitch += 12
            while pitch > 76:
                pitch -= 12
            raw.append(pitch)
        voicing = sorted(set(raw))
        while len(voicing) < 4:
            voicing.append(min(79, voicing[-1] + 5))
        candidates.append(voicing[:4])
        # First & second inversions around center
        inv1 = sorted([voicing[0] + 12 if voicing[0] + 12 <= 77 else voicing[0]] + voicing[1:4])
        candidates.append(inv1[:4])

    if not prev_voicing:
        return min(candidates, key=lambda v: abs(sum(v) / len(v) - center_midi))

    def voice_cost(v: list[int]) -> float:
        move = sum(abs(a - b) for a, b in zip(v, prev_voicing))
        center_pen = abs(sum(v) / len(v) - center_midi) * 0.35
        return move + center_pen

    return min(candidates, key=voice_cost)


def notes_to_musepattern(
    notes: list[dict[str, Any]],
    key_root: str = "C",
    scale_mode: str = "major",
    bars: int = 4,
    time_sig: str = "4/4",
) -> str:
    """Encode rests, octave shifts, and simultaneous notes in numbered notation."""
    tonic = 60 + NOTE_TO_PC.get(key_root, 0)
    scale = SCALE_SEMITONES.get(scale_mode, SCALE_SEMITONES["major"])
    beats = quarter_beats_per_bar(time_sig)
    grouped: list[dict[float, list[dict[str, Any]]]] = [{} for _ in range(max(1, bars))]
    for note in notes:
        beat = round(float(note.get("beat", 0)), 3)
        if 0 <= beat < beats * len(grouped):
            grouped[int(beat // beats)].setdefault(beat, []).append(note)

    def degree(pitch: int) -> str:
        octaves, pc = divmod(pitch - tonic, 12)
        # Include the next tonic for leading tones in pentatonic scales.
        iv = min([*scale, 12], key=lambda v: abs(v - pc))
        if iv == 12:
            octaves += 1
            pc -= 12
            iv = 0
        accidental = "#" * (pc - iv) + "b" * (iv - pc)
        return f"{scale.index(iv) + 1}{accidental}" + "+" * octaves + "-" * -octaves

    def span_marker(span: float) -> str:
        return {1.0: "", 0.5: "_", 0.25: "="}.get(round(span, 3), f":{span:.3f}".rstrip("0").rstrip("."))

    result = []
    for bar_idx, events in enumerate(grouped):
        tokens = []
        cursor = float(bar_idx * beats)
        starts = sorted(events)
        for index, start in enumerate(starts):
            if start - cursor >= 0.001:
                tokens.append("0" + span_marker(start - cursor))
            group = events[start]
            pitches = [degree(int(n.get("pitch", 60))) for n in group]
            value = pitches[0] if len(pitches) == 1 else "[" + ",".join(pitches) + "]"
            following = starts[index + 1] if index + 1 < len(starts) else (bar_idx + 1) * beats
            duration = max(float(n.get("duration", 1.0)) for n in group)
            span = min(duration / 0.92, following - start)
            # Prefer compact notation for semiquavers and quavers played slightly staccato.
            snapped = round(span * 4) / 4
            if snapped and abs(snapped - span) <= 0.05 and snapped <= following - start + 0.001:
                span = snapped
            tokens.append(value + span_marker(max(0.001, span)))
            cursor = start + span
        result.append(" ".join(tokens) or "0")
    return " | ".join(result)


def musepattern_to_notes(
    pattern: str,
    key_root: str = "C",
    scale_mode: str = "major",
    velocity: int = 90,
    time_sig: str = "4/4",
) -> list[dict[str, Any]]:
    """Parse legacy MusePattern plus [1,3,5] voicings and :n beat spans."""
    tonic = 60 + NOTE_TO_PC.get(key_root, 0)
    scale = SCALE_SEMITONES.get(scale_mode, SCALE_SEMITONES["major"])
    beats = quarter_beats_per_bar(time_sig)
    notes: list[dict[str, Any]] = []
    bars = [b.strip() for b in pattern.split("|") if b.strip()]
    for bar_idx, bar_str in enumerate(bars):
        cursor = float(bar_idx * beats)
        bar_limit = float((bar_idx + 1) * beats)
        previous: list[dict[str, Any]] = []
        for token in bar_str.split():
            if cursor >= bar_limit - 0.0005:
                break
            if token == "-" and previous:
                for note in previous:
                    note["duration"] = round(note["duration"] + 1.0, 3)
                cursor += 1.0
                continue
            value, _, span = token.partition(":")
            if span and re.fullmatch(r"\d{1,3}(?:\.\d{1,3})?", span):
                duration = max(0.001, float(span))
            elif value.endswith(("=", "_")):
                duration = 0.25 if value.endswith("=") else 0.5
                value = value[:-1]
            else:
                duration = 1.0
            duration = min(duration, bar_limit - cursor)
            previous = []
            for item in value.removeprefix("[").removesuffix("]").split(","):
                match = re.fullmatch(r"([1-7])([#b]{0,2})(\++|-+)?", item)
                if not match:
                    continue
                degree = (int(match[1]) - 1) % len(scale)
                accidental = match[2].count("#") - match[2].count("b")
                octaves = (match[3] or "").count("+") - (match[3] or "").count("-")
                previous.append({
                    "beat": round(cursor, 3),
                    "duration": max(0.001, round(duration * 0.92, 3)),
                    "pitch": max(0, min(127, tonic + scale[degree] + accidental + octaves * 12)),
                    "velocity": velocity,
                })
            notes.extend(previous)
            cursor += duration if previous or value == "0" else 0.5
    return notes


def _deterministic_rng(seed_str: str) -> random.Random:
    digest = hashlib.sha256(seed_str.encode("utf-8")).hexdigest()
    return random.Random(int(digest[:16], 16))


def _compose_drum_layer(
    pack: dict[str, Any], kind: str, energy: float, rng: random.Random, time_sig: str = "4/4",
) -> dict[str, list[int]]:
    patterns = pack.get("drum_patterns", {})
    base = copy.deepcopy(patterns.get("Chorus" if energy >= 0.72 else "Verse") or next(iter(patterns.values())))
    for lane in DRUM_LANES:
        base.setdefault(lane, [0] * 16)
    kit_id = str(pack.get("instruments", {}).get("drums", "retro_linn"))

    if kind == "Intro" and energy < 0.45:
        base["snare"] = [0] * 16
        base["clap"] = [0] * 16
        if kit_id in ("soft_brush_kit", "rnb_pocket"):
            base["rim"][4] = 1
            base["rim"][12] = 1
    elif energy > 0.80:
        # Subtle pickup ghost kick, open-hat lift, downbeat crash impact & bar-end tom fill
        base["kick"][14] = 1
        base["ohh"][15] = 1
        base["crash"][0] = 1
        if kind in ("Chorus", "PreChorus") or kit_id in ("cinematic_toms", "tight_rock_kit"):
            base["tom"][14] = 1
            base["tom"][15] = 1
    else:
        if rng.random() < 0.4:
            base["chh"][7] = 1
        if kit_id == "cinematic_toms":
            base["tom"][6] = 1
            base["tom"][14] = 1
        elif kit_id in ("soft_brush_kit", "rnb_pocket") and kind in ("Verse", "Bridge"):
            base["rim"][10] = 1
        if kind == "Chorus":
            base["crash"][0] = 1
    if time_sig != "4/4":
        # Revoice the backbeat for waltz (4+4+4) or compound duple (6+6).
        base = {lane: row[:12] for lane, row in base.items()}
        backbeats = (6,) if time_sig == "6/8" else (4, 8)
        base["kick"] = [int(s == 0 or (s not in backbeats and hit)) for s, hit in enumerate(base["kick"])]
        for lane in ("snare", "clap", "rim"):
            if any(base[lane]):
                base[lane] = [int(s in backbeats) for s in range(12)]
        if energy >= 0.7:
            base["ohh"][-1] = 1
    return base


def _compose_bass_layer(
    chords: list[dict[str, Any]],
    drum_grid: dict[str, list[int]],
    bars: int,
    energy: float,
    rng: random.Random,
    time_sig: str = "4/4",
    key_root: str = "C",
    scale_mode: str = "major",
) -> list[dict[str, Any]]:
    """LEGO Step 2: Bass listens to Kick hits in `drum_grid` and locks onto chord roots/fifths."""
    bass_notes: list[dict[str, Any]] = []
    scale = {(NOTE_TO_PC.get(key_root,0)+iv)%12 for iv in SCALE_SEMITONES.get(scale_mode,SCALE_SEMITONES["major"])}
    beats = quarter_beats_per_bar(time_sig)
    steps = beats * 4
    kick = drum_grid.get("kick", [1, 0, 0, 0] * beats)[:steps]
    for bar in range(bars):
        chord = chords[bar % len(chords)]
        root_pc, intervals = parse_chord_symbol(chord["symbol"])
        root_midi = 36 + root_pc if (36 + root_pc) >= 38 else 48 + root_pc
        fifth_midi = root_midi + (intervals[2] if len(intervals) > 2 else 7)
        octave_midi = root_midi + 12 if root_midi < 48 else root_midi - 12

        active_steps = [s for s, hit in enumerate(kick) if hit] or [0, 8]
        if energy >= 0.72 and 6 not in active_steps:
            active_steps = sorted(set(active_steps + [6, steps - 4, steps - 2]))

        if bar + 1 < bars and energy >= .55:
            active_steps = sorted(set(active_steps + [steps - 2]))
        for idx, step in enumerate(active_steps):
            beat = bar * beats + step * 0.25
            next_step = active_steps[idx + 1] if idx + 1 < len(active_steps) else steps
            dur = max(0.22, min(1.5, (next_step - step) * 0.25 * 0.9))
            if step == 0:
                pitch = root_midi
            elif step >= steps - 4 and rng.random() < 0.65:
                pitch = fifth_midi if fifth_midi <= 57 else root_midi - 5
            elif energy >= 0.75 and idx % 2 == 1:
                pitch = octave_midi
            else:
                pitch = root_midi
            approach = bar + 1 < bars and step == steps-2
            if approach:
                dest = parse_chord_symbol(chords[(bar+1) % len(chords)]["symbol"])[0]
                target = (36 if dest >= 2 else 48) + dest
                # Approach from the nearest degree below the next root. Sparse
                # compound grooves expose every non-diatonic passing note.
                pitch = next(p for p in range(target-1,target-13,-1) if p%12 in scale)
                if pitch<33:
                    pitch += 12
            bass_notes.append(
                {
                    "beat": round(beat, 3),
                    "duration": round(dur, 3),
                    "pitch": int(max(33, min(60, pitch))),
                    "velocity": int(84 + energy * 24),
                    "slide": approach,
                }
            )
    return bass_notes


def _compose_melody_and_arp_layers(
    chords: list[dict[str, Any]],
    bars: int,
    kind: str,
    energy: float,
    key_root: str,
    scale_mode: str,
    rng: random.Random,
    seed_motif_intervals: list[int] | None = None,
    time_sig: str = "4/4",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """LEGO Step 4: Melody & Arp weave over voice-led `chords` with phrase breathing rests."""
    melody: list[dict[str, Any]] = []
    arp: list[dict[str, Any]] = []
    register_lift = 5 if kind == "Chorus" else (2 if kind == "PreChorus" else 0)

    rhythm_templates = (
        [[0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0], [0.0, 0.75, 1.5, 2.0, 2.5, 3.0]]
        if energy >= 0.68
        else [[0.0, 1.0, 1.5, 2.5], [0.0, 0.5, 1.5, 2.0, 3.0]]
    )

    beats = quarter_beats_per_bar(time_sig)
    if time_sig == "6/8":
        rhythm_templates = [[0, 0.5, 1.0, 1.5, 2.0], [0, 1.0, 1.5, 2.0]]
    elif time_sig == "3/4":
        rhythm_templates = [[0, 1.0, 1.5, 2.0], [0, 0.5, 1.0, 2.0]]
    from .motif_composer import motif_pitch
    if kind == "Chorus" and beats == 4:
        rhythm_templates = [[0,.5,1,1.5,2,2.75,3],[0,.5,1,1.5,2,2.75,3]]
    prev_pitch = snap_pitch_to_scale(64 + register_lift, key_root, scale_mode)
    for bar in range(bars):
        chord = chords[bar % len(chords)]
        voicing = chord.get("midi_voicing", [60, 64, 67, 71])
        chord_pcs = {p % 12 for p in voicing}

        # Arpeggio texture layer
        arp_subdiv = 0.5 if energy < 0.7 else 0.25
        steps = int(beats / arp_subdiv)
        for s in range(steps):
            if energy < 0.35 and s % 2 == 1:
                continue
            vp = voicing[s % len(voicing)] + (12 if s % 4 == 3 else 0)
            arp.append(
                {
                    "beat": round(bar * beats + s * arp_subdiv, 3),
                    "duration": round(arp_subdiv * 0.85, 3),
                    "pitch": int(min(84, vp)),
                    "velocity": int(52 + energy * 22) + (8 if time_sig == "6/8" and s * arp_subdiv in (0, 1.5) else 0),
                }
            )

        if kind in ("Intro", "Outro") and bar % 2 == 1:
            # Leave instrumental breathing bar in Intro/Outro
            continue

        onsets = rhythm_templates[(bar + (1 if kind == "Chorus" else 0)) % len(rhythm_templates)]
        # Leave phrase-end breathing room on odd bars (every 2-bar subphrase)
        if bar % 2 == 1 and len(onsets) > 3:
            onsets = [o for o in onsets if o <= 2.5]

        for j, onset in enumerate(onsets):
            next_onset = onsets[j + 1] if j + 1 < len(onsets) else beats - 0.5
            dur = max(0.35, min(1.5, (next_onset - onset) * 0.92))
            pitch = motif_pitch(kind,bar,j,onset,chord_pcs,prev_pitch,seed_motif_intervals,
                                key_root,scale_mode,time_sig)

            melody.append(
                {
                    "beat": round(bar * beats + onset, 3),
                    "duration": round(dur, 3),
                    "pitch": int(pitch),
                    "velocity": int(84 + energy * 24) + (8 if time_sig == "6/8" and onset == 1.5 else 0),
                }
            )
            prev_pitch = int(pitch)

    return melody, arp


def _compose_drum_fill_bar(base_grid: dict[str, list[int]], kind: str, energy: float) -> dict[str, list[int]]:
    """Builds a musical 1-bar section-ending drum transition fill (snare build + descending tom roll)."""
    fill = copy.deepcopy(base_grid)
    steps = len(fill["kick"])
    for lane in DRUM_LANES:
        fill.setdefault(lane, [0] * steps)
    if kind == "Outro":
        # Gentle decrescendo resolve on final bar of Outro
        for s in range(steps // 2, steps):
            fill["chh"][s] = 0
            fill["snare"][s] = 0
        fill["crash"][0] = 1
        return fill

    # Build a six-step snare and tom transition at the end of the bar.
    for s in range(steps - 6, steps):
        fill["chh"][s] = 0
    if energy >= 0.52:
        fill["snare"][-6] = 1
        fill["snare"][-4] = 1
        fill["tom"][-3:] = [1, 1, 1]
        fill["kick"][-1] = 1
        fill["ohh"][-5] = 1
    else:
        fill["rim"][-4] = 1
        fill["tom"][-2] = 1
        fill["ohh"][-1] = 1
    return fill


def _select_section_lyrics(
    pack: dict[str, Any],
    language_mode: str,
    kind: str,
    bars: int,
    wish_text: str,
    section_id: str = "",
) -> list[str]:
    from .lyric_playwright import lines
    return lines(wish_text, language_mode, kind, section_id, bars, pack.get("id",""))


def _compose_auxiliary_track_notes(
    sec: SectionSpec,
    tracks_mix: list[TrackMixSpec],
    eff_key_root: str,
    scale_mode: str,
    rng: random.Random,
    time_sig: str = "4/4",
) -> dict[str, list[dict[str, Any]]]:
    """Composes section-aware Dynamic Orchestration parts (Harmony, Solo/Obligato, Rhythm, Pad, Perc, Custom)."""
    track_notes: dict[str, list[dict[str, Any]]] = {}
    beats = quarter_beats_per_bar(time_sig)
    sid_low = sec.id.lower()
    is_verse_1 = sec.kind == "Verse" and ("1" in sid_low or sid_low == "verse")
    is_chorus = sec.kind in ("Chorus", "Final Chorus")
    is_pre = sec.kind == "PreChorus"
    is_bridge = sec.kind == "Bridge"
    is_solo_sec = sec.kind in ("Intro", "Interlude", "Outro")

    # Build occupied vocal beat intervals so `lead_solo` weaves into vocal breathing gaps (Obligato)
    occupied_beats: list[tuple[float, float]] = []
    if sec.lyrics_lines:
        for mn in sec.melody_notes:
            b0 = float(mn.get("beat", 0.0))
            b1 = b0 + float(mn.get("duration", 0.5))
            occupied_beats.append((b0, b1))

    def _is_vocal_resting(b_test: float) -> bool:
        if not occupied_beats:
            return True
        return all(not (b0 - 0.15 <= b_test <= b1 + 0.10) for b0, b1 in occupied_beats)

    for tr in tracks_mix:
        if tr.name in ("vocal", "chords", "bass", "drums", "arp"):
            continue
        if tr.active_sections and (sec.id not in tr.active_sections and sec.kind not in tr.active_sections):
            track_notes[tr.name] = []
            continue

        role = infer_track_role(tr.name, tr.role)
        notes: list[dict[str, Any]] = []

        if role == "harmony":
            if tr.name == "vocal_adlibs":
                if sec.chords and (is_chorus or sec.kind == "Outro"):
                    for bar in range(1, sec.bars+1):
                        if notes and bar * beats - notes[-1]["beat"] < 2 * beats:
                            continue
                        end = bar * beats
                        if not any(t.beat_start < end and t.beat_start+t.duration_beats > end-.5
                                   for t in sec.lyric_tokens):
                            notes.append(dict(beat=end-.5, duration=.45, pitch=(sec.chords[(bar-1) % len(sec.chords)].get("midi_voicing") or [69])[-1],
                                              velocity=63, vowel="ooh"))
            elif is_chorus and sec.energy >= .6:
                prev = None
                for token in sec.lyric_tokens:
                    p = token.midi_pitch
                    if tr.name != "vocal_double":
                        options = [snap_pitch_to_scale(p+d, eff_key_root, scale_mode)
                                   for d in (4, 7, 9, -9, 12, -12)]
                        p = min(options, key=lambda k: abs(k-(prev or p+4))+.48*abs(k-p-4)
                                + 20*(k > 82 or k < 48))
                    prev = p
                    notes.append(dict(beat=token.beat_start, duration=token.duration_beats, pitch=p, velocity=74))

        elif role == "lead_solo":
            if is_solo_sec:
                # Spotlight instrumental Hook Motif / Virtuoso Solo!
                for idx, mn in enumerate(sec.melody_notes):
                    lift = 12 if (sec.kind == "Interlude" and idx % 5 == 0 and int(mn.get("pitch", 64)) <= 70) else 0
                    notes.append({
                        "beat": round(float(mn.get("beat", 0.0)), 3),
                        "duration": round(float(mn.get("duration", 0.5)) * 1.04, 3),
                        "pitch": int(min(84, int(mn.get("pitch", 65)) + lift)),
                        "velocity": min(118, int(88 + sec.energy * 26)),
                    })
            elif not is_verse_1:
                # Phrase-end Vocal-Gap Obligato counter-melody over the final three eighth notes
                for b in range(sec.bars):
                    if b % 2 == 1 and sec.chords:
                        ch = sec.chords[b % len(sec.chords)]
                        voicing = ch.get("midi_voicing") or [60, 64, 67]
                        for sub_off, iv in ((2.5, 0), (3.0, 2), (3.5, 4)):
                            bt = (b + 1) * beats - 4 + sub_off
                            if _is_vocal_resting(bt):
                                p = snap_pitch_to_scale(voicing[-1] + iv, eff_key_root, scale_mode)
                                notes.append({
                                    "beat": round(bt, 3),
                                    "duration": 0.45,
                                    "pitch": int(max(60, min(83, p))),
                                    "velocity": int(70 + sec.energy * 22),
                                })

        elif role == "rhythm":
            # Rhythm Guitar / Secondary Comping: rests in Intro & first half of Verse 1, drives Verse 2 / Pre / Chorus / Solo
            start_bar = sec.bars // 2 if is_verse_1 else (sec.bars if sec.kind == "Intro" and sec.energy < 0.45 else 0)
            hits = (0.0, 1.5, 2.0, 3.0) if sec.energy >= 0.65 else (0.0, 2.0)
            if time_sig == "6/8":
                hits = (0.0, 1.0, 1.5, 2.5) if sec.energy >= 0.65 else (0.0, 1.5)
            elif time_sig == "3/4":
                hits = (0.0, 1.0, 2.0)
            for b in range(start_bar, sec.bars):
                if not sec.chords:
                    continue
                voicing = sec.chords[b % len(sec.chords)].get("midi_voicing") or [60, 64, 67]
                for h_off in hits:
                    for vp in voicing[:3]:
                        notes.append({
                            "beat": round(b * beats + h_off, 3),
                            "duration": 0.42 if sec.energy >= 0.65 else 0.9,
                            "pitch": int(vp),
                            "velocity": int(64 + sec.energy * 24),
                        })

        elif role == "pad":
            # Strings / Brass Pad: tacet in Verse 1 & quiet Intro, swells in PreChorus, full lush sustain in Chorus & Bridge 2nd half
            if is_chorus or is_pre or sec.kind == "Interlude" or (is_bridge and sec.bars >= 4):
                start_b = (sec.bars // 2) if (is_bridge and sec.energy < 0.55) else 0
                for b in range(start_b, sec.bars):
                    if not sec.chords:
                        continue
                    voicing = sec.chords[b % len(sec.chords)].get("midi_voicing") or [60, 64, 67]
                    top_notes = [min(84, int(p) + (12 if p < 62 else 0)) for p in voicing[-3:]]
                    for vp in top_notes:
                        notes.append({
                            "beat": round(float(b * beats), 3),
                            "duration": beats - 0.15,
                            "pitch": int(vp),
                            "velocity": int(58 + sec.energy * 26),
                        })

        elif role == "bass":
            # Sub-foundation layer locks onto bar downbeats one octave below or unison with bass root
            if sec.energy >= 0.55 or is_chorus:
                for b in range(sec.bars):
                    if not sec.chords:
                        continue
                    c_root, _ = parse_chord_symbol(str(sec.chords[b % len(sec.chords)].get("symbol", "C")))
                    notes.append({
                        "beat": round(float(b * beats), 3),
                        "duration": beats - 0.5,
                        "pitch": int(36 + c_root),
                        "velocity": int(76 + sec.energy * 20),
                    })

        elif role == "perc" or tr.instrument in DRUM_KIT_IDS:
            # Auxiliary Percussion FX (`lane` hits encoded cleanly in `track_notes`)
            for b in range(sec.bars):
                if is_chorus or sec.kind == "Interlude":
                    if b == 0:
                        notes.append({"beat": 0.0, "duration": 0.5, "lane": "crash", "pitch": 49, "velocity": 106})
                    notes.append({"beat": round(b * beats + 1.5, 3), "duration": 0.2, "lane": "rim", "pitch": 37, "velocity": 76})
                    notes.append({"beat": round((b + 1) * beats - 0.5, 3), "duration": 0.2, "lane": "rim", "pitch": 37, "velocity": 80})
                elif not is_verse_1 and sec.energy >= 0.45:
                    notes.append({"beat": round(b * beats + 2.0, 3), "duration": 0.2, "lane": "rim", "pitch": 37, "velocity": 68})
                if b == sec.bars - 1 and sec.has_drum_fill and sec.kind != "Outro":
                    notes.append({"beat": round((b + 1) * beats - 1.0, 3), "duration": 0.25, "lane": "tom", "pitch": 45, "velocity": 96})
                    notes.append({"beat": round((b + 1) * beats - 0.5, 3), "duration": 0.25, "lane": "tom", "pitch": 45, "velocity": 104})

        else:
            # Custom user-added melodic/arp/chord track (`custom_*`)
            for b in range(sec.bars):
                if not sec.chords:
                    continue
                voicing = sec.chords[b % len(sec.chords)].get("midi_voicing") or [60, 64, 67]
                for step_idx, beat_off in enumerate(range(beats) if sec.energy >= 0.5 else strong_beats(time_sig)):
                    vp = voicing[(b + step_idx) % len(voicing)]
                    notes.append({
                        "beat": round(b * beats + beat_off, 3),
                        "duration": 0.75,
                        "pitch": int(min(84, vp + (12 if rng.random() < 0.25 else 0))),
                        "velocity": int(64 + sec.energy * 22),
                    })

        track_notes[tr.name] = notes
    return track_notes

def compose_section_lego(
    section_id: str,
    kind: str,
    label: str,
    bars: int,
    energy: float,
    chord_symbols: list[str],
    pack: dict[str, Any],
    key_root: str,
    scale_mode: str,
    language_mode: str,
    wish_text: str,
    seed_tag: str,
    seed_motif_intervals: list[int] | None = None,
    existing_lyrics: list[str] | None = None,
    key_offset_semitones: int = 0,
    tracks_mix: list[TrackMixSpec] | None = None,
    time_sig: str = "4/4",
) -> SectionSpec:
    beats = quarter_beats_per_bar(time_sig)
    rng = _deterministic_rng(f"{wish_text}:{section_id}:{seed_tag}")
    eff_key_root = transpose_note_name(key_root, key_offset_semitones)
    eff_chord_symbols = [transpose_chord_symbol(s, key_offset_semitones) for s in chord_symbols]

    # Voice-led Chords
    chords: list[dict[str, Any]] = []
    prev_v: list[int] | None = None
    for b in range(bars):
        sym = eff_chord_symbols[b % len(eff_chord_symbols)]
        voicing = build_smooth_chord_voicing(sym, prev_voicing=prev_v, center_midi=62 + int(energy * 4) + key_offset_semitones)
        chords.append({"bar": b, "beat": float(b * beats), "duration": float(beats), "symbol": sym, "midi_voicing": voicing})
        prev_v = voicing

    # LEGO 1 -> 2 -> 4
    drum_grid = _compose_drum_layer(pack, kind, energy, rng, time_sig)
    from .comping_groove import ghost_notes
    ghost_notes(drum_grid, energy)
    drum_fill_grid = _compose_drum_fill_bar(drum_grid, kind, energy)
    bass_notes = _compose_bass_layer(chords, drum_grid, bars, energy, rng, time_sig, eff_key_root, scale_mode)
    melody_notes, arp_notes = _compose_melody_and_arp_layers(
        chords=chords,
        bars=bars,
        kind=kind,
        energy=energy,
        key_root=eff_key_root,
        scale_mode=scale_mode,
        rng=rng,
        seed_motif_intervals=seed_motif_intervals,
        time_sig=time_sig,
    )

    lyrics = (
        list(existing_lyrics)
        if existing_lyrics is not None
        else _select_section_lyrics(pack, language_mode, kind, bars, wish_text, section_id=section_id)
    )
    sec = SectionSpec(
        id=section_id,
        kind=kind,
        label=label,
        bars=bars,
        energy=round(energy, 2),
        chords=chords,
        melody_notes=melody_notes,
        bass_notes=bass_notes,
        drum_grid=drum_grid,
        arp_notes=arp_notes,
        lyrics_lines=lyrics,
        key_offset_semitones=int(key_offset_semitones),
        has_drum_fill=True,
        drum_fill_grid=drum_fill_grid,
    )
    if lyrics:
        fit_lyric_melody(sec, language_mode, eff_key_root, scale_mode, time_sig)
        auto_fix_section_prosody(sec, key_root=eff_key_root, scale_mode=scale_mode, language_mode=language_mode, time_sig=time_sig)
    from .audio.vocal_articulation import phrase
    phrase(sec, pack.get("id", ""))
    sec.pattern_dsl = notes_to_musepattern(sec.melody_notes, key_root=eff_key_root, scale_mode=scale_mode, bars=bars, time_sig=time_sig)
    if tracks_mix:
        sec.track_notes = _compose_auxiliary_track_notes(sec, tracks_mix, eff_key_root, scale_mode, rng, time_sig)
    return sec


def default_tracks_mix(pack: dict[str, Any], vocal_gender: str = "female") -> list[TrackMixSpec]:
    inst = pack.get("instruments", {})
    pack_id = str(pack.get("id", "citypop_1984"))
    base_tracks = [
        TrackMixSpec(
            name="vocal",
            role="vocal",
            label="主唱 / 主旋律 (Lead)",
            instrument=inst.get("vocal", "airy_pop"),
            gain_db=1.2,
            pan=0.0,
            mute=(vocal_gender == "instrumental"),
            eq_high_db=1.5,
            reverb_send=0.26,
            sidechain_duck=0.0,
        ),
        TrackMixSpec(
            name="chords",
            role="chords",
            label="主和声键盘/吉他 (Chords)",
            instrument=inst.get("chords", "rhodes_ep"),
            gain_db=-2.2,
            pan=-0.16,
            eq_mid_db=0.5,
            reverb_send=0.30,
            sidechain_duck=0.28,
        ),
        TrackMixSpec(
            name="bass",
            role="bass",
            label="低音律动 (Bass)",
            instrument=inst.get("bass", "funky_bass"),
            gain_db=-1.0,
            pan=0.0,
            eq_low_db=2.0,
            reverb_send=0.05,
            sidechain_duck=0.35,
        ),
        TrackMixSpec(
            name="drums",
            role="drums",
            label="主鼓组节拍 (Drums)",
            instrument=inst.get("drums", "retro_linn"),
            gain_db=0.0,
            pan=0.0,
            eq_low_db=1.2,
            eq_high_db=1.0,
            reverb_send=0.12,
            sidechain_duck=0.0,
        ),
        TrackMixSpec(
            name="arp",
            role="arp",
            label="琶音与织体 (Arp & Pluck)",
            instrument=inst.get("arp", "brass_bell_arp"),
            gain_db=-4.5,
            pan=0.22,
            eq_high_db=2.0,
            reverb_send=0.38,
            sidechain_duck=0.22,
        ),
    ]
    extras = pack.get("ensemble") or GENRE_EXTRA_ENSEMBLE_TRACKS.get(pack_id) or GENRE_EXTRA_ENSEMBLE_TRACKS["citypop_1984"]
    for ex in extras:
        tr_spec = TrackMixSpec.from_dict(ex)
        if tr_spec.role == "harmony" and vocal_gender == "instrumental":
            tr_spec.mute = True
        base_tracks.append(tr_spec)
    if vocal_gender != "instrumental" and any(x in pack_id for x in ("pop", "rnb", "rock")):
        for name, label, gain in (("harmony","和声",-9), ("vocal_double","叠唱",-11), ("vocal_adlibs","即兴应答",-12)):
            if not any(t.name == name for t in base_tracks):
                base_tracks.append(TrackMixSpec(name, label, "ethereal_choir", gain, role="harmony"))
    return base_tracks[:MAX_DYNAMIC_TRACKS]


def _derive_song_title(wish_text: str, pack: dict[str, Any]) -> str:
    clean = re.sub(r"[，。！？,.!?、\s]+", " ", wish_text).strip()
    if not clean:
        return pack.get("name", "未命名音愿").split("·")[0].strip()
    first_seg = clean.split()[0]
    return first_seg[:14]


def build_song_form_plan(
    form_preset: str,
    bpm: int,
    mood_y: float,
    prog_primary: list[str],
    prog_chorus: list[str],
    prog_bridge: list[str],
    *,
    game_loop_mode: bool = False,
    target_duration_seconds: float | None = None,
    time_sig: str = "4/4",
) -> list[tuple[str, str, str, int, float, list[str], int]]:
    """Returns `[(id, kind, label, bars, energy, chords, key_offset_semitones), ...]` up to 10 minutes."""
    preset = (form_preset or "").strip().lower()
    if game_loop_mode and preset not in ("sketch_45s", "game_loop_64b"):
        preset = "game_loop_64b"
    if not preset:
        preset = "game_loop_64b" if game_loop_mode else "standard_3m15s"

    # Tempo compensation so fast 150-180 BPM J-Rock doesn't rush through a full song in 1m50s
    fast_mul = 2 if (bpm >= 142 and preset in ("standard_3m15s", "epic_5m30s")) else 1

    if preset == "sketch_45s":
        if game_loop_mode:
            plan = [
                ("explore_1", "Verse", "Calm 探索层段", 4, max(0.32, mood_y * 0.65), prog_primary, 0),
                ("tension_1", "PreChorus", "Tension 潜行递进段", 4, min(0.75, mood_y * 0.85 + 0.15), prog_primary, 0),
                ("combat_1", "Chorus", "Combat 核心高潮循环段", 8, min(0.96, mood_y * 0.9 + 0.25), prog_chorus, 0),
            ]
        else:
            plan = [
                ("intro_1", "Intro", "前奏 Intro", 4, max(0.28, mood_y * 0.55), prog_primary, 0),
                ("verse_1", "Verse", "主歌 Verse", 8, max(0.45, mood_y * 0.75), prog_primary, 0),
                ("chorus_1", "Chorus", "副歌 Chorus", 8, min(0.96, mood_y * 0.88 + 0.22), prog_chorus, 0),
                ("outro_1", "Outro", "尾奏 Outro", 4, max(0.30, mood_y * 0.50), prog_primary, 0),
            ]
    elif preset == "game_loop_64b":
        plan = [
            ("explore_1", "Verse", "Calm 遗迹探索 A", 16, max(0.30, mood_y * 0.58), prog_primary, 0),
            ("mystery_1", "Bridge", "Mystery 迷雾潜行 B", 16, max(0.46, mood_y * 0.70), prog_bridge, 0),
            ("tension_1", "PreChorus", "Tension 危机逼近 C", 16, min(0.80, mood_y * 0.85 + 0.15), prog_primary, 0),
            ("combat_1", "Chorus", "Combat 史诗决战 D", 16, min(0.97, mood_y * 0.92 + 0.24), prog_chorus, 0),
        ]
    elif preset == "epic_5m30s":
        plan = [
            ("intro_1", "Intro", "序章引子 Overture", 8 * fast_mul, max(0.28, mood_y * 0.50), prog_primary, 0),
            ("verse_1", "Verse", "主歌 1 · 叙事留白", 12 * fast_mul, max(0.40, mood_y * 0.68), prog_primary, 0),
            ("prechorus_1", "PreChorus", "导歌 1 · 暗涌铺垫", 8, min(0.72, mood_y * 0.82 + 0.10), prog_bridge, 0),
            ("chorus_1", "Chorus", "副歌 1 · 主题绽放", 12 * fast_mul, min(0.88, mood_y * 0.86 + 0.18), prog_chorus, 0),
            ("interlude_1", "Interlude", "间奏 1 · 器乐对话 Solo", 8 * fast_mul, max(0.62, mood_y * 0.78), prog_primary, 0),
            ("verse_2", "Verse", "主歌 2 · 律动推进", 12 * fast_mul, max(0.52, mood_y * 0.76), prog_primary, 0),
            ("prechorus_2", "PreChorus", "导歌 2 · 弦乐渐强", 8, min(0.78, mood_y * 0.85 + 0.14), prog_bridge, 0),
            ("chorus_2", "Chorus", "副歌 2 · 全编制共鸣", 12 * fast_mul, min(0.92, mood_y * 0.88 + 0.22), prog_chorus, 0),
            ("interlude_2", "Interlude", "大段华彩独奏 Virtuoso Solo", 16, min(0.90, mood_y * 0.88 + 0.18), prog_chorus, 0),
            ("bridge_1", "Bridge", "桥段 Bridge · 呼吸沉潜", 8, max(0.42, mood_y * 0.64), prog_bridge, 0),
            ("final_chorus_1", "Chorus", "终极副歌 A · 升调爆发 (+2)", 12 * fast_mul, min(0.97, mood_y * 0.92 + 0.25), prog_chorus, 2),
            ("final_chorus_2", "Chorus", "终极副歌 B · 辉煌延展 (+2)", 12, 0.98, prog_chorus, 2),
            ("outro_1", "Outro", "终章大尾奏 Grand Coda (+2)", 12, max(0.32, mood_y * 0.52), prog_primary, 2),
        ]
    else:
        # `standard_3m15s` full commercial radio single (~80..120 bars -> ~2m50s..3m35s)
        plan = [
            ("intro_1", "Intro", "前奏 Hook 引子", 4 * fast_mul, max(0.32, mood_y * 0.55), prog_primary, 0),
            ("verse_1", "Verse", "主歌 1 · 素白叙事", 8 * fast_mul, max(0.42, mood_y * 0.70), prog_primary, 0),
            ("prechorus_1", "PreChorus", "导歌 1 · 情绪推进", 4 * fast_mul, min(0.68, mood_y * 0.80 + 0.08), prog_bridge, 0),
            ("chorus_1", "Chorus", "副歌 1 · 记忆点爆发", 8 * fast_mul, min(0.88, mood_y * 0.86 + 0.18), prog_chorus, 0),
            ("interlude_1", "Interlude", "间奏 Solo · 器乐独奏", 8, max(0.64, mood_y * 0.78), prog_primary, 0),
            ("verse_2", "Verse", "主歌 2 · 层次展开", 8 * fast_mul, max(0.52, mood_y * 0.76), prog_primary, 0),
            ("prechorus_2", "PreChorus", "导歌 2 · 弦乐铺陈", 4 * fast_mul, min(0.74, mood_y * 0.84 + 0.12), prog_bridge, 0),
            ("chorus_2", "Chorus", "副歌 2 · 全乐队推进", 8 * fast_mul, min(0.92, mood_y * 0.88 + 0.20), prog_chorus, 0),
            ("bridge_1", "Bridge", "桥段 Bridge · 留白转折", 8, max(0.46, mood_y * 0.65), prog_bridge, 0),
            ("final_chorus", "Chorus", "终极副歌 · 升调高潮 (+2)", 12, min(0.98, mood_y * 0.92 + 0.26), prog_chorus, 2),
            ("outro_1", "Outro", "尾奏 Outro · 动机回响 (+2)", 8, max(0.32, mood_y * 0.50), prog_primary, 2),
        ]

    if target_duration_seconds is not None and target_duration_seconds > 0:
        clamped_target = max(30.0, min(600.0, float(target_duration_seconds)))
        target_bars = round(clamped_target * max(48, bpm) / (60 * quarter_beats_per_bar(time_sig)))
        current_bars = sum(x[3] for x in plan)
        cycle_templates = [
            ("interlude_ext", "Interlude", "器乐变奏展开 Solo", 8, min(0.86, mood_y * 0.84 + 0.14), prog_bridge, 0),
            ("chorus_ext", "Chorus", "副歌重现叠奏", 8, min(0.95, mood_y * 0.90 + 0.22), prog_chorus, 2 if not game_loop_mode else 0),
        ]
        ext_idx = 0
        while current_bars + 8 <= target_bars and len(plan) < 28:
            base_id, b_kind, b_lbl, b_bars, b_en, b_prog, b_key = cycle_templates[ext_idx % len(cycle_templates)]
            insert_pos = max(1, len(plan) - 2)
            plan.insert(insert_pos, (f"{base_id}_{ext_idx + 1}", b_kind, b_lbl, b_bars, b_en, b_prog, b_key))
            current_bars += b_bars
            ext_idx += 1
        while current_bars > target_bars + 6 and len(plan) > 4:
            # Trim middle non-essential section or shrink bars cleanly to even multiples of 4
            rem_pos = len(plan) // 2
            sid, sk, sl, sb, se, sp, so = plan[rem_pos]
            if sb > 4:
                plan[rem_pos] = (sid, sk, sl, max(4, sb - 4), se, sp, so)
                current_bars -= 4
            else:
                plan.pop(rem_pos)
                current_bars -= sb
        # Match the target to the nearest complete bar, including fast songs at the section count cap.
        while current_bars != target_bars:
            growing = current_bars < target_bars
            candidates = [idx for idx, row in enumerate(plan) if growing or row[3] > (1 if row[1] in ("Intro", "Outro") else 2)]
            if not candidates:
                break
            index = (min if growing else max)(candidates, key=lambda i: plan[i][3])
            sid, sk, sl, sb, se, sp, so = plan[index]
            delta = 1 if growing else -1
            plan[index] = (sid, sk, sl, sb + delta, se, sp, so)
            current_bars += delta

    return plan


def compose_wish_blueprint(
    wish_text: str,
    genre_pack_id: str | None = None,
    language_mode: str = "zh",
    vocal_gender: str = "female",
    mood_x: float = 0.62,
    mood_y: float = 0.58,
    bpm_override: int | None = None,
    key_override: str | None = None,
    game_loop_mode: bool = False,
    variant_key: str = "A",
    style_dna: StyleDNA | None = None,
    seed_motif_intervals: list[int] | None = None,
    packs_dir: str | None = None,
    router: MultiModelRouter | None = None,
    form_preset: str | None = None,
    target_duration_seconds: float | None = None,
    time_sig: str = "4/4",
    lyrics_draft: str = "",
    use_byok_playwright: bool = False,
) -> WishBlueprint:
    """Composes a complete full-length multi-track `WishBlueprint` (up to 10 minutes, 8..24 tracks)."""
    reg = PackRegistry(packs_dir)
    chosen_pack_id = genre_pack_id or reg.infer_pack_from_wish(wish_text, game_loop_mode=game_loop_mode)
    pack = reg.get_pack(chosen_pack_id)
    active_router = router or MultiModelRouter()

    key_root = key_override or (style_dna.key_root if style_dna else str(pack.get("default_key", "F")))
    scale_mode = style_dna.scale_mode if style_dna else str(pack.get("scale_mode", "major"))
    if mood_x < 0.30 and scale_mode == "major" and not key_override and not style_dna:
        scale_mode = "minor"

    base_bpm = style_dna.bpm if style_dna else int(pack.get("default_bpm", 108))
    bpm_delta = int((mood_y - 0.5) * 20) + ({"A": 0, "B": 4, "C": -4}.get(variant_key, 0))
    bpm = bpm_override or max(56, min(196, base_bpm + bpm_delta))

    progs = pack.get("progressions", {"A": ["Fmaj7", "G7", "Em7", "Am7"]})
    prog_primary = list(
        style_dna.chord_progression_degrees
        if (style_dna and style_dna.chord_progression_degrees)
        else progs.get(variant_key) or progs.get("A") or ["Cmaj7", "Am7", "Fmaj7", "G7"]
    )
    prog_chorus = list(progs.get("B" if variant_key == "A" else "C") or prog_primary)
    prog_bridge = list(progs.get("C") or progs.get("B") or prog_primary)
    if game_loop_mode or bool(pack.get("game_loop_default", False)):
        game_loop_mode = True
        if "人声" not in wish_text and "歌" not in wish_text and not lyrics_draft.strip():
            vocal_gender = "instrumental"

    # Infer natural-language duration request if user typed e.g. "5分钟" or "6 min" or "长曲"
    inferred_target_sec = target_duration_seconds
    if inferred_target_sec is None:
        m_min = re.search(r"(\d+(?:\.\d+)?)\s*(?:分钟|分半?|min(?:ute)?s?)", wish_text, flags=re.IGNORECASE)
        if m_min:
            mins = float(m_min.group(1)) + (0.5 if "分半" in m_min.group(0) else 0.0)
            inferred_target_sec = max(30.0, min(600.0, mins * 60.0))

    resolved_preset = form_preset or (
        "game_loop_64b"
        if game_loop_mode
        else (
            "epic_5m30s"
            if (
                (inferred_target_sec and inferred_target_sec >= 250.0)
                or any(k in wish_text for k in ("史诗", "长曲", "大歌", "剧场版", "epic", "extended", "suite"))
            )
            else (
                "sketch_45s"
                if (inferred_target_sec and inferred_target_sec <= 75.0)
                else "standard_3m15s"
            )
        )
    )

    tracks_mix = default_tracks_mix(pack, vocal_gender=vocal_gender)
    named = orchestrate_wish(wish_text, tracks_mix)

    # Cohesive signature Hook Motif shared between Intro, Chorus & Interlude Solo
    if not seed_motif_intervals:
        hook_rng = _deterministic_rng(f"hook:{wish_text}:{variant_key}")
        seed_motif_intervals = [hook_rng.choice([1, 2, 2, 3, -1, -2]) for _ in range(4)]

    form = build_song_form_plan(
        form_preset=resolved_preset,
        bpm=bpm,
        mood_y=mood_y,
        prog_primary=prog_primary,
        prog_chorus=prog_chorus,
        prog_bridge=prog_bridge,
        game_loop_mode=game_loop_mode,
        target_duration_seconds=inferred_target_sec,
        time_sig=time_sig,
    )

    lyric_map = assign_lyrics(lyrics_draft, form)
    def assemble(script=None):
        return [compose_section_lego(
            section_id=sid,
            kind=skind,
            label=slabel,
            bars=sbars,
            energy=senergy,
            chord_symbols=script[sid]["chords"] if script and sid in script else schords,
            pack=pack,
            key_root=key_root,
            scale_mode=scale_mode,
            language_mode=language_mode,
            wish_text=wish_text,
            seed_tag=variant_key,
            seed_motif_intervals=seed_motif_intervals if skind in ("Intro", "Chorus", "Interlude", "Outro") else None,
            key_offset_semitones=skey_off,
            tracks_mix=tracks_mix,
            time_sig=time_sig,
            existing_lyrics=(lyric_map[sid] if lyric_map is not None else
                             script[sid]["lyrics"] if script and sid in script else None),
        )
            for sid, skind, slabel, sbars, senergy, schords, skey_off in form]
    from .audio.automation import arrange
    from .lyric_playwright import screenplay
    sections = screenplay(wish_text,language_mode,form,assemble,time_sig) if use_byok_playwright is True and lyric_map is None else None
    source = "byok" if sections else "local_playwright"
    sections = sections or assemble()

    lyric_lint = lint_lyrics_lines([ln for sec in sections for ln in sec.lyrics_lines])
    prompt_tags = (
        f"{pack.get('prompt_tags', '')}, {bpm} BPM, Key of {key_root} {scale_mode}, "
        f"lang:{language_mode}, vocal:{vocal_gender}, form:{resolved_preset}, tracks:{len(tracks_mix)}, variant:{variant_key}"
    )

    provenance = {
        "producer_routing": active_router.resolve_role("musicologist_producer"),
        "lyricist_routing": active_router.resolve_role("lyricist_draft"),
        "tagger_routing": active_router.resolve_role("fast_tagger_and_e2e"),
        "deterministic_guard": active_router.resolve_role("deterministic_guard"),
        "lyric_linter": lyric_lint,
        "variant": variant_key,
        "form_preset": resolved_preset,
        "pack_license": pack.get("license", "MIT"),
        "lyrics_source": "user_draft" if lyric_map is not None else source,
        "requested_instruments": named,
    }

    return WishBlueprint(
        automation_lanes=arrange(sections,quarter_beats_per_bar(time_sig),game_loop_mode,tracks_mix),
        title=_derive_song_title(wish_text, pack),
        wish_text=wish_text,
        genre_pack_id=pack["id"],
        language_mode=language_mode,
        vocal_gender=vocal_gender,
        key_root=key_root,
        scale_mode=scale_mode,
        bpm=bpm,
        time_sig=time_sig,
        mood_x=round(mood_x, 2),
        mood_y=round(mood_y, 2),
        game_loop_mode=game_loop_mode,
        ambience_texture=str(pack.get("ambience_default", "vinyl_breeze")),
        style_dna_id=style_dna.id if style_dna else "",
        form_preset=resolved_preset,
        sections=sections,
        tracks_mix=tracks_mix,
        prompt_tags_export=prompt_tags,
        provenance=provenance,
    )


def generate_wish_variants(
    wish_text: str,
    genre_pack_id: str | None = None,
    language_mode: str = "zh",
    vocal_gender: str = "female",
    mood_x: float = 0.62,
    mood_y: float = 0.58,
    game_loop_mode: bool = False,
    style_dna: StyleDNA | None = None,
    packs_dir: str | None = None,
    form_preset: str | None = None,
    target_duration_seconds: float | None = None,
    time_sig: str = "4/4",
    lyrics_draft: str = "",
    use_byok_playwright: bool = False,
    bpm_override: int | None = None,
    key_override: str | None = None,
) -> dict[str, WishBlueprint]:
    """Generates A/B/C distinct arrangement & harmonic blind-test variants for one wish."""
    variant_configs = [
        ("A", mood_x, mood_y),
        ("B", min(1.0, mood_x + 0.14), min(1.0, mood_y + 0.12)),
        ("C", max(0.08, mood_x - 0.16), max(0.15, mood_y - 0.10)),
    ]
    out: dict[str, WishBlueprint] = {}
    for vkey, mx, my in variant_configs:
        out[vkey] = compose_wish_blueprint(
            wish_text=wish_text,
            genre_pack_id=genre_pack_id,
            language_mode=language_mode,
            vocal_gender=vocal_gender,
            mood_x=mx,
            mood_y=my,
            game_loop_mode=game_loop_mode,
            variant_key=vkey,
            style_dna=style_dna,
            packs_dir=packs_dir,
            form_preset=form_preset,
            target_duration_seconds=target_duration_seconds,
            time_sig=time_sig,
            lyrics_draft=lyrics_draft,
            use_byok_playwright=use_byok_playwright,
            bpm_override=bpm_override,
            key_override=key_override,
        )
    return out


def apply_local_rewish(
    blueprint: WishBlueprint,
    target_section_id: str,
    rewish_instruction: str,
    new_lyrics_lines: list[str] | None = None,
    new_chord_symbols: list[str] | None = None,
    energy_delta: float | None = None,
    packs_dir: str | None = None,
) -> tuple[WishBlueprint, dict[str, Any]]:
    """Applies a localized Re-Wish to `target_section_id` ONLY; locked and non-target sections stay 100% untouched."""
    updated = WishBlueprint.from_dict(blueprint.to_dict())
    reg = PackRegistry(packs_dir)
    pack = reg.get_pack(updated.genre_pack_id)

    target_idx = next((i for i, s in enumerate(updated.sections) if s.id == target_section_id), None)
    if target_idx is None:
        raise ValueError(f"Section '{target_section_id}' not found.")

    sec = updated.sections[target_idx]
    if sec.locked:
        return updated, {
            "modified": False,
            "section_id": target_section_id,
            "reason": "Target section is locked (`locked=True`); unlock before re-wishing.",
        }

    inst_low = rewish_instruction.lower()
    inferred_delta = energy_delta
    if inferred_delta is None:
        if any(w in inst_low for w in ["燃", "爆发", "密集", "激昂", "强烈", "drop", "energetic", "harder", "intense"]):
            inferred_delta = 0.22
        elif any(w in inst_low for w in ["安静", "轻柔", "留白", "舒缓", "收敛", "soft", "calm", "sparse"]):
            inferred_delta = -0.22
        else:
            inferred_delta = 0.05

    next_energy = max(0.12, min(0.98, sec.energy + inferred_delta))
    if new_chord_symbols:
        chord_syms = list(new_chord_symbols)
    elif any(w in inst_low for w in ["爵士", "色彩", "转和弦", "借用", "伤感", "jazz", "reharmonize", "color"]):
        progs = pack.get("progressions", {})
        chord_syms = list(progs.get("C") or progs.get("B") or [c["symbol"] for c in sec.chords])
    else:
        chord_syms = [str(c.get("symbol", "C")) for c in sec.chords]

    lyrics_to_use = new_lyrics_lines if new_lyrics_lines is not None else sec.lyrics_lines

    rebuilt = compose_section_lego(
        section_id=sec.id,
        kind=sec.kind,
        label=sec.label,
        bars=sec.bars,
        energy=next_energy,
        chord_symbols=[transpose_chord_symbol(s, -sec.key_offset_semitones) for s in chord_syms],
        pack=pack,
        key_root=updated.key_root,
        scale_mode=updated.scale_mode,
        language_mode=updated.language_mode,
        wish_text=f"{updated.wish_text}::{rewish_instruction}",
        seed_tag=hashlib.md5(rewish_instruction.encode("utf-8")).hexdigest()[:6],
        existing_lyrics=lyrics_to_use,
        time_sig=updated.time_sig,
        key_offset_semitones=sec.key_offset_semitones,
        tracks_mix=updated.tracks_mix,
    )
    updated.sections[target_idx] = rebuilt
    prosody_info = evaluate_and_align_section(
        updated.sections[target_idx],
        language_mode=updated.language_mode,
        time_sig=updated.time_sig,
    )
    lint_info = lint_lyrics_lines(updated.sections[target_idx].lyrics_lines)
    return updated, {
        "modified": True,
        "section_id": target_section_id,
        "new_energy": rebuilt.energy,
        "chords": [c["symbol"] for c in rebuilt.chords],
        "prosody": prosody_info,
        "lyric_lint": lint_info,
    }


def reroll_single_track(
    blueprint: WishBlueprint,
    track_name: str,
    seed_salt: str = "reroll",
    section_id: str | None = None,
    packs_dir: str | None = None,
) -> WishBlueprint:
    """`LEGO Pipeline` Single-Track Reroll: regenerates ONLY `track_name` while keeping all other tracks untouched."""
    updated = WishBlueprint.from_dict(blueprint.to_dict())
    reg = PackRegistry(packs_dir)
    pack = reg.get_pack(updated.genre_pack_id)

    beats = updated.beats_per_bar()
    for sec in updated.sections:
        if sec.locked or (section_id and sec.id != section_id):
            continue
        rng = _deterministic_rng(f"{updated.wish_text}:{sec.id}:{track_name}:{seed_salt}")
        eff_key_root = transpose_note_name(updated.key_root, sec.key_offset_semitones)
        if track_name == "drums":
            sec.drum_grid = _compose_drum_layer(pack, sec.kind, sec.energy, rng, updated.time_sig)
            sec.drum_fill_grid = _compose_drum_fill_bar(sec.drum_grid, sec.kind, sec.energy)
        elif track_name == "bass":
            sec.bass_notes = _compose_bass_layer(sec.chords, sec.drum_grid, sec.bars, sec.energy, rng, updated.time_sig,
                                                 transpose_note_name(updated.key_root,sec.key_offset_semitones),updated.scale_mode)
        elif track_name == "chords":
            progs = list(pack.get("progressions", {}).values())
            alt_prog = [
                transpose_chord_symbol(s, sec.key_offset_semitones)
                for s in (progs[rng.randrange(len(progs))] if progs else [c["symbol"] for c in sec.chords])
            ]
            prev_v = None
            new_chords = []
            for b in range(sec.bars):
                sym = alt_prog[b % len(alt_prog)]
                voicing = build_smooth_chord_voicing(sym, prev_voicing=prev_v)
                new_chords.append({"bar": b, "beat": float(b * beats), "duration": float(beats), "symbol": sym, "midi_voicing": voicing})
                prev_v = voicing
            sec.chords = new_chords
        elif track_name in ("vocal", "melody", "arp"):
            mel, arp = _compose_melody_and_arp_layers(
                chords=sec.chords,
                bars=sec.bars,
                kind=sec.kind,
                energy=sec.energy,
                key_root=eff_key_root,
                scale_mode=updated.scale_mode,
                rng=rng,
                time_sig=updated.time_sig,
            )
            if track_name in ("vocal", "melody"):
                sec.melody_notes = mel
                if sec.lyrics_lines:
                    if updated.time_sig != "4/4" or updated.provenance.get("lyrics_source") == "user_draft":
                        fit_lyric_melody(sec, updated.language_mode, eff_key_root, updated.scale_mode, updated.time_sig)
                    auto_fix_section_prosody(
                        sec,
                        key_root=eff_key_root,
                        scale_mode=updated.scale_mode,
                        language_mode=updated.language_mode,
                        time_sig=updated.time_sig,
                    )
                sec.pattern_dsl = notes_to_musepattern(
                    sec.melody_notes,
                    key_root=eff_key_root,
                    scale_mode=updated.scale_mode,
                    bars=sec.bars,
                    time_sig=updated.time_sig,
                )
            if track_name == "arp":
                sec.arp_notes = arp
        else:
            target_specs = [t for t in updated.tracks_mix if t.name == track_name]
            if target_specs:
                re_aux = _compose_auxiliary_track_notes(sec, target_specs, eff_key_root, updated.scale_mode, rng, updated.time_sig)
                sec.track_notes[track_name] = re_aux.get(track_name, [])

    return updated


def populate_single_track_across_sections(blueprint: WishBlueprint, track_spec: TrackMixSpec) -> None:
    """Generates idiomatic section-aware notes for a newly added dynamic track across unlocked sections."""
    for sec in blueprint.sections:
        if sec.locked:
            continue
        eff_key_root = transpose_note_name(blueprint.key_root, sec.key_offset_semitones)
        rng = _deterministic_rng(f"{blueprint.wish_text}:{sec.id}:{track_spec.name}:{track_spec.instrument}")
        gen = _compose_auxiliary_track_notes(sec, [track_spec], eff_key_root, blueprint.scale_mode, rng, blueprint.time_sig)
        sec.track_notes[track_spec.name] = gen.get(track_spec.name, [])
