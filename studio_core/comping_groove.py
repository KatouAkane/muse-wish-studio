"""Beat-domain accompaniment. Keep the score quantized, offset only playback."""
import random


def style_for(genre, instrument):
    if "rock" in genre:
        return "power_drive"
    if "citypop" in genre or "funk" in genre or "rnb" in genre:
        return "funk_syncopated"
    if "finger" in genre or "finger" in instrument:
        return "guitar_fingerpick"
    if "guitar" in instrument:
        return "guitar_strum"
    if "piano" in instrument or "ballad" in genre:
        return "piano_arpeggio"
    return "sustained_pad"


def comping_events(section, blueprint, instrument):
    style = section.comping_style
    if style == "auto":
        style = style_for(blueprint.genre_pack_id, instrument)
    rng = random.Random(section.id + style)
    meter = blueprint.beats_per_bar()
    pulse = 1.5 if blueprint.time_sig == "6/8" else 1.
    for chord in section.chords:
        start = float(chord.get("beat", 0))
        length = float(chord.get("duration", meter))
        keys = sorted(chord.get("midi_voicing") or [60, 64, 67])
        for step in range(min(meter * section.bars * 4, round(length * 4))):
            pos = step / 4
            accent = pos % pulse == 0
            notes = keys
            if style == "funk_syncopated":
                if step % int(8*pulse) not in (0, 3, 6, 10):
                    continue
                sustain = .31 if accent else .18
            elif step % 2:
                continue
            elif style == "sustained_pad":
                if step:
                    continue
                sustain = length
            elif style in ("piano_arpeggio", "guitar_fingerpick"):
                pattern = (0, 2, 1, 3, 2, 1) if style.startswith("guitar") else (0, 1, 2, 3, 2, 1)
                notes = [keys[pattern[step//2 % 6] % len(keys)]]
                if not step and style.startswith("piano"):
                    notes = [max(21, keys[0]-12), keys[0]]
                sustain = .86
            elif style == "power_drive":
                notes, sustain = [keys[0]-12, keys[0]-5], .34
            else:
                notes, sustain = (keys if accent else keys[::-1]), (.42 if accent else .24)
            delay = 0 if blueprint.game_loop_mode or not pos else rng.choice((-1, 1))*rng.uniform(.004, .012)
            for index, key in enumerate(notes):
                offset = delay + (.009*index if style == "guitar_strum" else 0)
                beat = start + pos + offset * blueprint.bpm / 60
                duration = min(sustain, start + length - beat)
                if duration > .01 and beat >= 0:
                    yield dict(beat=beat, duration=duration, pitch=key,
                               velocity=chord.get('velocities',{}).get(str(key), (94 if accent else 72) + rng.randrange(-6, 7)))


def drum_velocity(lane, step, meter, value):
    if value > 1:
        return min(127, value)
    if not value:
        return 0
    pulse = 6 if meter == "6/8" else 4
    return (108 if step % pulse == 0 else 83) - (12 if lane == "chh" else 0)


def ghost_notes(grid, energy):
    if energy > .52:
        for lane, pos, strength in (("snare", -3, 34), ("chh", 3, 39)):
            row = grid.get(lane)
            if row and len(row) > 4 and not row[pos] and any(row):
                row[pos] = strength
