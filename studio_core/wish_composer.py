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

from .lyric_style_linter import lint_lyrics_lines
from .models import SectionSpec, StyleDNA, TrackMixSpec, WishBlueprint
from .model_router import MultiModelRouter
from .pack_loader import PackRegistry
from .prosody_guard import (
    NOTE_TO_PC,
    SCALE_SEMITONES,
    auto_fix_section_prosody,
    evaluate_and_align_section,
    snap_pitch_to_scale,
)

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
    "dim7": [0, 3, 6, 9],
}


def parse_chord_symbol(symbol: str) -> tuple[int, list[int]]:
    """Parses a chord symbol like `Fmaj9`, `F#m7`, `Bbmaj7`, `C7sus4` into `(root_pc, intervals)`."""
    s = symbol.strip()
    m = re.match(r"^([A-G](?:#|b)?)(.*)$", s)
    if not m:
        return 0, [0, 4, 7]
    root_str, qual = m.group(1), m.group(2).split("/")[0].strip()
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


def build_smooth_chord_voicing(
    symbol: str,
    prev_voicing: list[int] | None = None,
    center_midi: int = 62,
) -> list[int]:
    """Computes a smooth 4-voice keyboard voicing (`52..76`) minimizing semitone movement from `prev_voicing`."""
    root_pc, intervals = parse_chord_symbol(symbol)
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
) -> str:
    """Converts MIDI `melody_notes` into clean MIT `MusePattern` numbered-jianpu DSL."""
    root_pc = NOTE_TO_PC.get(key_root, 0)
    scale = SCALE_SEMITONES.get(scale_mode, SCALE_SEMITONES["major"])
    pc_to_deg = {(root_pc + iv) % 12: str(idx + 1) for idx, iv in enumerate(scale[:7])}

    bar_tokens: list[list[str]] = [[] for _ in range(max(1, bars))]
    for n in sorted(notes, key=lambda x: float(x.get("beat", 0.0))):
        beat = float(n.get("beat", 0.0))
        dur = float(n.get("duration", 1.0))
        pitch = int(n.get("pitch", 60))
        b_idx = min(bars - 1, max(0, int(beat // 4)))

        deg = pc_to_deg.get(pitch % 12)
        if deg is None:
            deg = pc_to_deg.get((pitch - 1) % 12, "1") + "#"
        oct_shift = (pitch - (60 + root_pc)) // 12
        oct_mark = "+" * max(0, oct_shift) if oct_shift > 0 else "-" * max(0, -oct_shift)
        dur_mark = "=" if dur <= 0.3 else ("_" if dur <= 0.65 else ("-" if dur >= 1.75 else ""))
        bar_tokens[b_idx].append(f"{deg}{oct_mark}{dur_mark}")

    return " | ".join(" ".join(bt) if bt else "0" for bt in bar_tokens)


def musepattern_to_notes(
    pattern: str,
    key_root: str = "C",
    scale_mode: str = "major",
    velocity: int = 90,
) -> list[dict[str, Any]]:
    """Parses MIT `MusePattern` DSL (e.g., `1 2 3 5_ 6_ | 5 - 3 2`) into MIDI `melody_notes`."""
    root_pc = NOTE_TO_PC.get(key_root, 0)
    scale = SCALE_SEMITONES.get(scale_mode, SCALE_SEMITONES["major"])
    notes: list[dict[str, Any]] = []

    bars = [b.strip() for b in pattern.split("|") if b.strip()]
    for bar_idx, bar_str in enumerate(bars):
        cursor = float(bar_idx * 4)
        bar_limit = float((bar_idx + 1) * 4)
        for tok in bar_str.split():
            if cursor >= bar_limit - 0.01:
                break
            if tok in ("0", "0_", "0="):
                dur = 0.25 if "=" in tok else (0.5 if "_" in tok else 1.0)
                cursor += dur
                continue
            if tok == "-" and notes:
                notes[-1]["duration"] = round(float(notes[-1]["duration"]) + 1.0, 3)
                cursor += 1.0
                continue
            m = re.match(r"^([1-7])(#|b)?(\++|-+)?([_=]|-+)?$", tok)
            if not m:
                cursor += 0.5
                continue
            deg_idx = (int(m.group(1)) - 1) % len(scale)
            acc = 1 if m.group(2) == "#" else (-1 if m.group(2) == "b" else 0)
            oct_str = m.group(3) or ""
            oct_offset = oct_str.count("+") - oct_str.count("-")
            dur_str = m.group(4) or ""
            if dur_str == "=":
                dur = 0.25
            elif dur_str == "_":
                dur = 0.5
            elif "-" in dur_str:
                dur = 1.0 + float(dur_str.count("-"))
            else:
                dur = 1.0

            pitch = max(48, min(84, 60 + root_pc + scale[deg_idx] + acc + oct_offset * 12))
            actual_dur = min(dur, bar_limit - cursor)
            notes.append(
                {
                    "beat": round(cursor, 3),
                    "duration": round(max(0.2, actual_dur * 0.92), 3),
                    "pitch": pitch,
                    "velocity": velocity,
                }
            )
            cursor += actual_dur
    return notes


def _deterministic_rng(seed_str: str) -> random.Random:
    digest = hashlib.sha256(seed_str.encode("utf-8")).hexdigest()
    return random.Random(int(digest[:16], 16))


def _compose_drum_layer(pack: dict[str, Any], kind: str, energy: float, rng: random.Random) -> dict[str, list[int]]:
    patterns = pack.get("drum_patterns", {})
    base = copy.deepcopy(patterns.get("Chorus" if energy >= 0.72 else "Verse") or next(iter(patterns.values())))
    for lane in ("kick", "snare", "chh", "ohh", "clap"):
        base.setdefault(lane, [0] * 16)
    if kind == "Intro" and energy < 0.45:
        base["snare"] = [0] * 16
        base["clap"] = [0] * 16
    elif energy > 0.80:
        # Subtle pickup ghost kick or open-hat lift
        base["kick"][14] = 1
        base["ohh"][15] = 1
    elif rng.random() < 0.4:
        base["chh"][7] = 1
    return base


def _compose_bass_layer(
    chords: list[dict[str, Any]],
    drum_grid: dict[str, list[int]],
    bars: int,
    energy: float,
    rng: random.Random,
) -> list[dict[str, Any]]:
    """LEGO Step 2: Bass listens to Kick hits in `drum_grid` and locks onto chord roots/fifths."""
    bass_notes: list[dict[str, Any]] = []
    kick = drum_grid.get("kick", [1, 0, 0, 0] * 4)
    for bar in range(bars):
        chord = chords[bar % len(chords)]
        root_pc, intervals = parse_chord_symbol(chord["symbol"])
        root_midi = 36 + root_pc if (36 + root_pc) >= 38 else 48 + root_pc
        fifth_midi = root_midi + (intervals[2] if len(intervals) > 2 else 7)
        octave_midi = min(59, root_midi + 12)

        active_steps = [s for s, hit in enumerate(kick) if hit] or [0, 8]
        if energy >= 0.72 and 6 not in active_steps:
            active_steps = sorted(set(active_steps + [6, 12, 14]))

        for idx, step in enumerate(active_steps):
            beat = bar * 4.0 + step * 0.25
            next_step = active_steps[idx + 1] if idx + 1 < len(active_steps) else 16
            dur = max(0.22, min(1.5, (next_step - step) * 0.25 * 0.9))
            if step == 0:
                pitch = root_midi
            elif step >= 12 and rng.random() < 0.65:
                pitch = fifth_midi if fifth_midi <= 57 else root_midi - 5
            elif energy >= 0.75 and idx % 2 == 1:
                pitch = octave_midi
            else:
                pitch = root_midi
            bass_notes.append(
                {
                    "beat": round(beat, 3),
                    "duration": round(dur, 3),
                    "pitch": int(max(33, min(60, pitch))),
                    "velocity": int(84 + energy * 24),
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

    prev_pitch = snap_pitch_to_scale(64 + register_lift, key_root, scale_mode)
    for bar in range(bars):
        chord = chords[bar % len(chords)]
        voicing = chord.get("midi_voicing", [60, 64, 67, 71])
        chord_pcs = {p % 12 for p in voicing}

        # Arpeggio texture layer
        arp_subdiv = 0.5 if energy < 0.7 else 0.25
        steps = int(4.0 / arp_subdiv)
        for s in range(steps):
            if energy < 0.35 and s % 2 == 1:
                continue
            vp = voicing[s % len(voicing)] + (12 if s % 4 == 3 else 0)
            arp.append(
                {
                    "beat": round(bar * 4.0 + s * arp_subdiv, 3),
                    "duration": round(arp_subdiv * 0.85, 3),
                    "pitch": int(min(84, vp)),
                    "velocity": int(52 + energy * 22),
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
            next_onset = onsets[j + 1] if j + 1 < len(onsets) else 3.5
            dur = max(0.35, min(1.5, (next_onset - onset) * 0.92))
            if j == 0:
                # Anchor bar downbeat to a chord tone near prev_pitch + register contour
                chord_cands = []
                for oct_base in (60, 72):
                    for pc in chord_pcs:
                        p = oct_base + pc
                        if 58 <= p <= 79:
                            chord_cands.append(p)
                target_center = 67 + register_lift
                pitch = min(
                    chord_cands or [prev_pitch],
                    key=lambda p: abs(p - prev_pitch) * 0.65 + abs(p - target_center) * 0.35,
                )
            elif seed_motif_intervals and (j - 1) < len(seed_motif_intervals):
                step_iv = seed_motif_intervals[j - 1]
                pitch = snap_pitch_to_scale(prev_pitch + step_iv, key_root, scale_mode)
            else:
                step_choice = rng.choice([-3, -2, -1, 1, 2, 3, 4] if energy >= 0.65 else [-2, -1, 1, 2])
                pitch = snap_pitch_to_scale(prev_pitch + step_choice, key_root, scale_mode)
                pitch = max(58, min(79, pitch))

            melody.append(
                {
                    "beat": round(bar * 4.0 + onset, 3),
                    "duration": round(dur, 3),
                    "pitch": int(pitch),
                    "velocity": int(84 + energy * 24),
                }
            )
            prev_pitch = int(pitch)

    return melody, arp


def _select_section_lyrics(
    pack: dict[str, Any],
    language_mode: str,
    kind: str,
    bars: int,
    wish_text: str,
) -> list[str]:
    if kind in ("Intro", "Outro"):
        return []
    samples = pack.get("sample_lyrics", {})
    base_lang = language_mode.split("_")[0]
    pool_primary = list(samples.get(base_lang) or samples.get("zh") or [])
    pool_en = list(samples.get("en") or [])
    if not pool_primary:
        return []

    offset = 4 if kind in ("Chorus", "Bridge") and len(pool_primary) >= 8 else 0
    num_lines = max(2, bars // 2)
    chosen: list[str] = []
    for idx in range(num_lines):
        if language_mode in ("zh_en", "ja_en") and idx % 2 == 1 and pool_en:
            chosen.append(pool_en[(offset + idx) % len(pool_en)])
        else:
            chosen.append(pool_primary[(offset + idx) % len(pool_primary)])
    return chosen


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
) -> SectionSpec:
    rng = _deterministic_rng(f"{wish_text}:{section_id}:{seed_tag}")

    # Voice-led Chords
    chords: list[dict[str, Any]] = []
    prev_v: list[int] | None = None
    for b in range(bars):
        sym = chord_symbols[b % len(chord_symbols)]
        voicing = build_smooth_chord_voicing(sym, prev_voicing=prev_v, center_midi=62 + int(energy * 4))
        chords.append({"bar": b, "beat": float(b * 4), "duration": 4.0, "symbol": sym, "midi_voicing": voicing})
        prev_v = voicing

    # LEGO 1 -> 2 -> 4
    drum_grid = _compose_drum_layer(pack, kind, energy, rng)
    bass_notes = _compose_bass_layer(chords, drum_grid, bars, energy, rng)
    melody_notes, arp_notes = _compose_melody_and_arp_layers(
        chords=chords,
        bars=bars,
        kind=kind,
        energy=energy,
        key_root=key_root,
        scale_mode=scale_mode,
        rng=rng,
        seed_motif_intervals=seed_motif_intervals,
    )

    lyrics = (
        list(existing_lyrics)
        if existing_lyrics is not None
        else _select_section_lyrics(pack, language_mode, kind, bars, wish_text)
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
    )
    if lyrics:
        auto_fix_section_prosody(sec, key_root=key_root, scale_mode=scale_mode, language_mode=language_mode)
    sec.pattern_dsl = notes_to_musepattern(sec.melody_notes, key_root=key_root, scale_mode=scale_mode, bars=bars)
    return sec


def default_tracks_mix(pack: dict[str, Any], vocal_gender: str = "female") -> list[TrackMixSpec]:
    inst = pack.get("instruments", {})
    return [
        TrackMixSpec(
            name="vocal",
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
            label="和声铺底 (Chords)",
            instrument=inst.get("chords", "rhodes_ep"),
            gain_db=-2.0,
            pan=-0.15,
            eq_mid_db=0.5,
            reverb_send=0.30,
            sidechain_duck=0.28,
        ),
        TrackMixSpec(
            name="bass",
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
            label="鼓组节拍 (Drums)",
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
            label="琶音与氛围 (Arp & Air)",
            instrument=inst.get("arp", "brass_bell_arp"),
            gain_db=-4.5,
            pan=0.22,
            eq_high_db=2.0,
            reverb_send=0.38,
            sidechain_duck=0.22,
        ),
    ]


def _derive_song_title(wish_text: str, pack: dict[str, Any]) -> str:
    clean = re.sub(r"[，。！？,.!?、\s]+", " ", wish_text).strip()
    if not clean:
        return pack.get("name", "未命名音愿").split("·")[0].strip()
    first_seg = clean.split()[0]
    return first_seg[:14]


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
) -> WishBlueprint:
    """Composes a complete `WishBlueprint` with provenance metadata."""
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
    if game_loop_mode or bool(pack.get("game_loop_default", False)):
        game_loop_mode = True
        vocal_gender = "instrumental" if "人声" not in wish_text and "歌" not in wish_text else vocal_gender

    # Structure blueprint (Game Loop keeps tight 16-bar seamless cycle; Songs get Intro-Verse-Chorus-Outro)
    if game_loop_mode:
        form = [
            ("explore_1", "Verse", "Calm 探索层段", 4, max(0.32, mood_y * 0.65), prog_primary),
            ("tension_1", "PreChorus", "Tension 潜行递进段", 4, min(0.75, mood_y * 0.85 + 0.15), prog_primary),
            ("combat_1", "Chorus", "Combat 核心高潮循环段", 8, min(0.96, mood_y * 0.9 + 0.25), prog_chorus),
        ]
    else:
        form = [
            ("intro_1", "Intro", "前奏 Intro", 4, max(0.28, mood_y * 0.55), prog_primary),
            ("verse_1", "Verse", "主歌 Verse", 8, max(0.45, mood_y * 0.75), prog_primary),
            ("chorus_1", "Chorus", "副歌 Chorus", 8, min(0.96, mood_y * 0.88 + 0.22), prog_chorus),
            ("outro_1", "Outro", "尾奏 Outro", 4, max(0.30, mood_y * 0.50), prog_primary),
        ]

    sections = [
        compose_section_lego(
            section_id=sid,
            kind=skind,
            label=slabel,
            bars=sbars,
            energy=senergy,
            chord_symbols=schords,
            pack=pack,
            key_root=key_root,
            scale_mode=scale_mode,
            language_mode=language_mode,
            wish_text=wish_text,
            seed_tag=variant_key,
            seed_motif_intervals=seed_motif_intervals,
        )
        for sid, skind, slabel, sbars, senergy, schords in form
    ]

    lyric_lint = lint_lyrics_lines([ln for sec in sections for ln in sec.lyrics_lines])
    prompt_tags = (
        f"{pack.get('prompt_tags', '')}, {bpm} BPM, Key of {key_root} {scale_mode}, "
        f"lang:{language_mode}, vocal:{vocal_gender}, variant:{variant_key}"
    )

    provenance = {
        "producer_routing": active_router.resolve_role("musicologist_producer"),
        "lyricist_routing": active_router.resolve_role("lyricist_draft"),
        "tagger_routing": active_router.resolve_role("fast_tagger_and_e2e"),
        "deterministic_guard": active_router.resolve_role("deterministic_guard"),
        "lyric_linter": lyric_lint,
        "variant": variant_key,
        "pack_license": pack.get("license", "MIT"),
    }

    return WishBlueprint(
        title=_derive_song_title(wish_text, pack),
        wish_text=wish_text,
        genre_pack_id=pack["id"],
        language_mode=language_mode,
        vocal_gender=vocal_gender,
        key_root=key_root,
        scale_mode=scale_mode,
        bpm=bpm,
        time_sig="4/4",
        mood_x=round(mood_x, 2),
        mood_y=round(mood_y, 2),
        game_loop_mode=game_loop_mode,
        ambience_texture=str(pack.get("ambience_default", "vinyl_breeze")),
        style_dna_id=style_dna.id if style_dna else "",
        sections=sections,
        tracks_mix=default_tracks_mix(pack, vocal_gender=vocal_gender),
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
        chord_symbols=chord_syms,
        pack=pack,
        key_root=updated.key_root,
        scale_mode=updated.scale_mode,
        language_mode=updated.language_mode,
        wish_text=f"{updated.wish_text}::{rewish_instruction}",
        seed_tag=hashlib.md5(rewish_instruction.encode("utf-8")).hexdigest()[:6],
        existing_lyrics=lyrics_to_use,
    )
    updated.sections[target_idx] = rebuilt
    prosody_info = evaluate_and_align_section(
        updated.sections[target_idx],
        language_mode=updated.language_mode,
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

    for sec in updated.sections:
        if sec.locked or (section_id and sec.id != section_id):
            continue
        rng = _deterministic_rng(f"{updated.wish_text}:{sec.id}:{track_name}:{seed_salt}")
        if track_name == "drums":
            sec.drum_grid = _compose_drum_layer(pack, sec.kind, sec.energy, rng)
        elif track_name == "bass":
            sec.bass_notes = _compose_bass_layer(sec.chords, sec.drum_grid, sec.bars, sec.energy, rng)
        elif track_name == "chords":
            progs = list(pack.get("progressions", {}).values())
            alt_prog = progs[rng.randrange(len(progs))] if progs else [c["symbol"] for c in sec.chords]
            prev_v = None
            new_chords = []
            for b in range(sec.bars):
                sym = alt_prog[b % len(alt_prog)]
                voicing = build_smooth_chord_voicing(sym, prev_voicing=prev_v)
                new_chords.append({"bar": b, "beat": float(b * 4), "duration": 4.0, "symbol": sym, "midi_voicing": voicing})
                prev_v = voicing
            sec.chords = new_chords
        elif track_name in ("vocal", "melody", "arp"):
            mel, arp = _compose_melody_and_arp_layers(
                chords=sec.chords,
                bars=sec.bars,
                kind=sec.kind,
                energy=sec.energy,
                key_root=updated.key_root,
                scale_mode=updated.scale_mode,
                rng=rng,
            )
            if track_name in ("vocal", "melody"):
                sec.melody_notes = mel
                if sec.lyrics_lines:
                    auto_fix_section_prosody(
                        sec,
                        key_root=updated.key_root,
                        scale_mode=updated.scale_mode,
                        language_mode=updated.language_mode,
                    )
                sec.pattern_dsl = notes_to_musepattern(
                    sec.melody_notes,
                    key_root=updated.key_root,
                    scale_mode=updated.scale_mode,
                    bars=sec.bars,
                )
            if track_name == "arp":
                sec.arp_notes = arp

    return updated
