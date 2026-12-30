"""Phrase contours and harmonic colour choices."""
from .models import strong_beats
from .prosody_guard import NOTE_TO_PC, snap_pitch_to_scale


def motif_pitch(kind, bar, j, onset, pitches, prev, seed, key, mode, meter):
    hook = kind == "Chorus"
    series = seed or (2,1,-2,2)
    phase = bar % 4
    center = (68,70,67,71)[phase] if hook else (62,64,65,62)[phase]
    if kind == "PreChorus":
        center += min(bar,4)
    if j == 0:
        target = center if hook else (prev+center)/2
    elif hook and phase == 2 and j == 1:
        choices = [p for p in (prev+7,prev+9,prev+8) if p <= 81 and snap_pitch_to_scale(p,key,mode)==p]
        target = choices[0] if choices else prev+7
    else:
        step = series[(j-1)%len(series)]
        if phase == 3:
            step = -abs(step)
        if not hook:
            step = max(-2,min(2,step))
        target = prev + step
    if onset in strong_beats(meter):
        return min((p for p in range(58,82) if p%12 in pitches), key=lambda p: abs(target-p))
    return snap_pitch_to_scale(max(58,min(81,target)),key,mode)


def colors(symbol, key, before="", after=""):
    from .wish_composer import build_smooth_chord_voicing, parse_chord_symbol, PC_TO_NOTE
    pc, intervals = parse_chord_symbol(symbol)
    dominant = (pc-NOTE_TO_PC.get(key,0))%12 == 7 or (4 in intervals and 10 in intervals)
    if dominant:
        qualities = ("7","9","13","7sus4","9sus4","7alt","sus4")
    elif 3 in intervals:
        qualities = ("m","m6","m7","m9","m11","madd9","m6/9")
    else:
        qualities = ("","6","maj7","maj9","6/9","add9","sus4")
    choices = [PC_TO_NOTE[pc]+q for q in qualities]
    if dominant:
        choices.append(PC_TO_NOTE[(pc+6)%12]+"7alt")
    neighbors = [build_smooth_chord_voicing(x) for x in (before,after) if x]
    def score(item):
        return sum(abs(a-b) for v in neighbors for a,b in zip(v,item["midi_voicing"]))
    return sorted([dict(symbol=s,midi_voicing=build_smooth_chord_voicing(s,neighbors[0] if neighbors else None),
                        root=parse_chord_symbol(s)[0]) for s in choices if s!=symbol],key=score)
