"""F0 measurements and score-guided, duration-preserving local retuning."""
import numpy as np
from .vocal_articulation import estimate_pitch, formant_lock
from ..export.storyboard_grid import storyboard


def analyze(x, sr, bp, section="", blob=None):
    grid=storyboard(bp)
    if section and not any(c["id"]==section for c in grid["section_cuts"]):
        raise ValueError("未知段落")
    mono=x.mean(axis=1) if x.ndim==2 else x
    half, step, stride=round(.022*sr),round(.012*sr),max(1,sr//12000)
    spans=grid["words"]
    if not spans:
        for sec,cut in zip(bp.sections,grid["section_cuts"]):
            for note in sec.melody_notes:
                a=cut["start_ms"]+round(note["beat"]*60000/bp.bpm)
                spans.append(dict(section=sec.id,text="",pitch=note["pitch"],start_ms=a,
                                  end_ms=a+round(note["duration"]*60000/bp.bpm)))
    results=[]
    for i,w in enumerate(spans):
        if (section and section!=w["section"]) or (blob is not None and i!=blob):
            continue
        a,b=[round(sr*w[k]/1000) for k in ("start_ms","end_ms")]
        curve=[]
        for j in range(max(a,half),min(b,len(mono)-half),step):
            hz=estimate_pitch(mono[j-half:j+half:stride].astype(float),sr/stride)
            if hz>0:
                curve.append([round(j*1000/sr),round(float(69+12*np.log2(hz/440)),3)])
        if len(curve)>=2:
            center=float(np.median([p for _,p in curve]))
            results.append(dict(**w,id=i,center=round(center,3),curve=curve))
    return results


def _preserve_source_through_steps(original, correction, sr, *, fastest_hz=None):
    """Crossfade only newly introduced, isolated waveform steps back to the source.

    Smooth periodic changes and transients already present in the recording are
    untouched. This modifies the retuning residual, not the underlying vocal or
    the bus gain. Two adjacent samples at the detected step keep the dry source.
    """
    if len(original) < 3:
        return correction
    if not np.isfinite(correction).all():
        raise ValueError("修音生成无效采样")
    source_diff = np.diff(original, axis=0)
    original_step = np.max(np.abs(source_diff), axis=1)
    corrected_step = np.max(np.abs(source_diff + np.diff(correction, axis=0)), axis=1)
    introduced = (corrected_step >= .18) & (corrected_step > 2.5*original_step + .06)
    if not np.any(introduced):
        return correction
    from scipy.ndimage import distance_transform_edt, median_filter
    width = 2*max(2, round(.0004*sr)) + 1
    background = median_filter(corrected_step, size=width, mode="nearest")
    positions = np.flatnonzero(introduced & (corrected_step > 4*background + .04))
    if not len(positions):
        return correction
    keep = np.ones(len(original), dtype=bool)
    keep[positions] = keep[positions+1] = False
    fade = max(1, round(.0012*sr))
    if fastest_hz is not None and fastest_hz > 0:
        # Do not recycle so much original signal that consecutive glottal
        # periods lose most of their retuned residual. Preserve both dry
        # samples at the step, then restore within a small cycle fraction.
        fade = min(fade, max(2, round(.075*sr/fastest_hz)))
    distance = distance_transform_edt(keep)
    restore = distance < fade
    result = correction.copy()
    weight = np.sin(distance[restore] * (np.pi/(2*fade)))**2
    result[restore] *= weight[:,None]
    return result


def tune(x,sr,bp,strength,section="",blob=None,target=None):
    if not 0<=strength<=1 or (blob is not None and (target is None or not 24<=target<=100)):
        raise ValueError("修音参数越界")
    spans=analyze(x,sr,bp,section,blob)
    if not spans:
        raise ValueError("没有测到可修正的有声音块")
    out=x.copy()
    for w in spans:
        a,b=[round(sr*w[k]/1000) for k in ("start_ms","end_ms")]
        a,b=max(0,a),min(len(x),b)
        delta=((target if blob is not None else w["pitch"])-w["center"])*strength
        if abs(delta)<.005:
            continue
        if abs(delta)>12:
            if blob is not None:
                raise ValueError("一次最多移动一个八度")
            continue
        t=np.arange(b-a)/sr
        times,pitches=np.array(w["curve"]).T
        contour=np.interp(t*1000+w["start_ms"],times,pitches)
        ramp=np.minimum(1,np.minimum(t/.055,(t[-1]-t)/.04))
        # Translate the center, keeping measured modulation and portamento.
        hz=440*2**((contour+delta*np.sin(ramp*np.pi/2)-69)/12)
        blend=np.minimum(1,ramp*3)[:,None]
        dry=x[a:b].mean(axis=1)
        corrected=formant_lock(dry,hz,sr)
        residual=blend*(corrected-dry)[:,None]
        out[a:b]+=_preserve_source_through_steps(x[a:b], residual, sr, fastest_hz=float(hz.max()))
    return out
