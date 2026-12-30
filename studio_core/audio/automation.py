"""Global quarter-note automation, independent of tempo and sample rate."""
import math

from ..models import validate_lanes


def arrange(sections, beats, loop, tracks):
    total = sum(sec.bars for sec in sections)*beats
    volume, cutoff = {0: 1.}, {}
    start = 0
    for sec in sections:
        end = start + sec.bars*beats
        if sec.kind == "Intro":
            cutoff.update({start: 950., end: 18000.})
        if sec.kind == "PreChorus":
            volume.update({start: 1., end-beats: .91, end: 1.09, min(total, end+beats): 1.})
        if sec.kind == "Outro" and not loop:
            volume.update({start: 1., end: 0.})
        start = end
    if loop:
        volume[total] = volume[0]
        if cutoff:
            cutoff.update({total-beats: 18000., total: cutoff[0]})
    def points(values):
        return [dict(beat=float(t), value=v) for t,v in sorted(values.items())]
    lanes = {"master": {"volume": points(volume)}}
    for track in tracks:
        if cutoff and (track.role == "chords" or track.name == "strings_pad"):
            lanes[track.name] = {"filter_cutoff": points(cutoff)}
    return lanes


def curve(points, frames, rate, bpm):
    import numpy as np
    return np.interp(np.arange(frames), [p["beat"]*60*rate/bpm for p in points],
                     [p["value"] for p in points])


def effects(x, rate, bp, name, send=0, predelay=14):
    import numpy as np
    from scipy.signal import lfilter
    from .offline_synth import apply_stereo_reverb
    lanes = bp.automation_lanes.get(name, {}) if bp else {}
    if points := lanes.get("filter_cutoff"):
        # Continuous one-pole state even when the cutoff changes every 2 ms.
        step = max(1, rate//500)
        out = np.empty_like(x)
        state = np.zeros(2)
        values = np.interp(np.arange(0,len(x),step), [p["beat"]*60*rate/bp.bpm for p in points],
                           [p["value"] for p in points])
        for i, hz in enumerate(values):
            part = slice(i*step, (i+1)*step)
            if hz >= min(18000, rate*.49):
                out[part] = x[part]
            else:
                pole = math.exp(-math.tau*hz/rate)
                out[part], _ = lfilter([1-pole], [1,-pole], x[part], axis=0, zi=(pole*state)[None,:])
            state = out[part][-1]
        x = out
    if points := lanes.get("reverb_send"):
        send = curve(points,len(x),rate,bp.bpm)
    return apply_stereo_reverb(x,rate,send,predelay_ms=predelay)


def master_bus(x, rate, bp):
    from .mix_math import automate_fader
    return automate_fader(effects(x,rate,bp,"master"),rate,bp,"master",copy=False)
