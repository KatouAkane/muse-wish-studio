"""Non-destructive performance edits inside a prepared generation."""
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING
import io
import math
import re
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly
from scipy.ndimage import gaussian_filter1d
from ..dry_ownership import open_leaves, read_active_index, read_owned_take, require_legacy_index
from ..safe_fs import sha256_bytes, open_session_file, write_session_file

if TYPE_CHECKING:
    from ._dry_owner_edit import DryEditSource

pending = ContextVar("live_edit", default=None)
MAX_AUDIO = 256 << 20


def decode(raw, rate):
    if len(raw)>MAX_AUDIO or not (raw[:4]==b"fLaC" or raw[:4]==b"RIFF" and raw[8:12]==b"WAVE"):
        raise ValueError("需要 WAV 或 FLAC")
    if raw[:4]==b"RIFF":
        from .engine_router import _parse_wav_container_header
        _parse_wav_container_header(raw,"performance")
    with sf.SoundFile(io.BytesIO(raw)) as f:
        if (f.format not in ("WAV","WAVEX","FLAC") or f.channels not in (1,2)
                or not 8000<=f.samplerate<=192000 or not .02<=f.frames/f.samplerate<=660
                or f.frames*f.channels>128_000_000):
            raise ValueError("音频长度、采样率或声道超限")
        x = f.read(dtype="float32", always_2d=True)
        if len(x)!=f.frames or not np.isfinite(x).all() or np.max(abs(x))>16:
            raise ValueError("音频幅度异常")
        g = math.gcd(rate, f.samplerate)
        if rate != f.samplerate:
            x = resample_poly(x, rate//g, f.samplerate//g, axis=0)
    return np.repeat(x,2,axis=1) if x.shape[1]==1 else x


def wav(x, sr):
    f = io.BytesIO()
    sf.write(f,x,sr,format="WAV",subtype="FLOAT")
    return f.getvalue()


def window(bp, section, sr, n):
    if not section:
        return 0,n
    pos = 0
    for sec in bp.sections:
        end = pos+sec.bars*bp.beats_per_bar()
        if sec.id == section:
            if sec.locked:
                raise ValueError("请先解锁补录段落")
            return round(pos*60*sr/bp.bpm), min(n,round(end*60*sr/bp.bpm))
        pos=end
    raise ValueError("段落不存在")


def align(x, ref, sr, offset=0, auto=False, gate=-60):
    if not -150<=offset<=250 or not -90<=gate<=-25:
        raise ValueError("延迟或门限越界")
    step=max(1,round(sr*.005))
    def levels(y):
        return np.sqrt(np.mean(y[:len(y)//step*step].reshape(-1,step*2)**2,axis=1))
    env=levels(x)
    if auto:
        from scipy.signal import correlate, correlation_lags
        a,b=[np.maximum(0,np.diff(v)) for v in (env,levels(ref))]
        lags=correlation_lags(len(a),len(b))
        mask=(lags>=-30)&(lags<=50)
        score=correlate(a,b,method="fft")[mask]
        if score.max()>.16*np.linalg.norm(a)*np.linalg.norm(b):
            offset=int(np.clip(offset+lags[mask][score.argmax()]*5,-150,250))
    # Soft knee, bounded attenuation and look-ahead to keep breaths.
    from scipy.ndimage import maximum_filter1d
    gain=.2+.8*np.clip((20*np.log10(maximum_filter1d(env,17)+1e-10)-gate+6)/12,0,1)
    shaped=gaussian_filter1d(gain,3)
    y=np.zeros_like(ref)
    shift=round(sr*offset/1000)
    a,b=max(0,-shift),min(len(y),len(x)-shift)
    if b<=a:
        raise ValueError("延迟超出录音长度")
    y[a:b]=x[a+shift:b+shift]*np.interp(np.arange(a+shift,b+shift),np.arange(len(env))*step,shaped)[:,None]
    return y,offset


def punch(original, clip, start, sr):
    y=original.copy()
    stop=start+len(clip)
    y[start:stop]=clip
    n=min(round(.018*sr),len(clip)//2)
    theta=np.linspace(0,np.pi/2,n)[:,None]
    for i,t in ((start,theta),(stop-n,theta[::-1])):
        part=slice(i,i+n)
        y[part]=original[part]*np.cos(t)+y[part]*np.sin(t)
    return y


def update_take_metadata(meta, edit):
    """Keep original punch edges and three retained takes per track/section."""
    takes=meta.get("takes",{})
    if edit and edit.get("edges"):
        meta.setdefault("punch_edges",{})[edit["key"]]=edit["edges"]
    elif edit and edit.get("key","").endswith(":"):
        meta["punch_edges"]={k:v for k,v in meta.get("punch_edges",{}).items() if not k.startswith(edit["key"])}
    if edit and edit.get("clip"):
        key=edit["key"]
        takes[key]=[*takes.get(key,[])[-2:],sha256_bytes(edit["clip"])]
        meta["takes"]=takes
    new_clip=(edit or {}).get("clip")
    new_hash=sha256_bytes(new_clip) if new_clip else None
    return takes, new_clip, new_hash


def copy_takes(dry, dest, meta, edit, *, read_verified_take=None):
    """Carry only referenced content-addressed clips into a materialized dry owner."""
    takes, new_clip, new_hash = update_take_metadata(meta, edit)
    for digest in {v for row in takes.values() for v in row}:
        if not re.fullmatch("[a-f0-9]{64}",digest):
            raise ValueError("Invalid take")
        rel="take_"+digest+".wav"
        raw=new_clip
        if new_hash!=digest:
            if read_verified_take is not None:
                raw=read_verified_take(digest)
            else:
                with open_session_file(dry,rel,max_bytes=512<<20) as f:
                    raw=f.read()
        if sha256_bytes(raw)!=digest:
            raise ValueError("Take SHA-256 mismatch")
        write_session_file(dest,"dry/"+rel,lambda f:f.write(raw))


def _read_pinned_track(audio, owned, track, key="", take=0):
    meta = owned.mutable_metadata()
    if track not in owned.tracks:
        raise ValueError("未知录音轨")
    if take:
        row = meta.get("takes", {}).get(key, [])
        if not 1 <= take <= len(row):
            raise ValueError("未找到该遍录音")
        return read_owned_take(audio, owned, row[take - 1]), meta
    leaf = owned.tracks[track]
    with open_leaves(audio, owned, (leaf,)) as read:
        return read(leaf), meta


def capture_symbolic_edit(store, project, credential, track, prior_take=None):
    """Read physical edit inputs under the current project lock; do no DSP inside it."""
    from ._dry_owner_edit import DryEditSource

    with store.stable_audio_snapshot(project) as (current, audio):
        if current.render_manifests.get("audio") != credential:
            raise ValueError("Dry edit source changed")
        index = read_active_index(audio, credential, expected_tracks=credential["stems"])
        source = DryEditSource.capture(current, credential, track, index)
        raw, meta = _read_pinned_track(audio, index, track)
        clip = _read_pinned_track(audio, index, track, *prior_take)[0] if prior_take is not None else None

    def decode_owned(data):
        frames, rate = sf.read(io.BytesIO(data), dtype="float32", always_2d=True)
        if rate != credential["sample_rate"] or frames.shape[1] != 2 or not np.isfinite(frames).all():
            raise ValueError("Invalid dry performance input")
        return frames

    return source, decode_owned(raw), meta, decode_owned(clip) if clip is not None else None


@dataclass(frozen=True)
class _RetainedHarmonyWitness:
    """Internal only: the exact symbolic owner authorized for this pilot."""
    ownership: "DryEditSource"


def _prepare_retained_harmony(store, project, credential, section_id, digest):
    """Read one current retained take and edit only the scored dry Harmony slot."""
    from ._dry_owner_edit import DryEditSource
    from .vocal_articulation import _synthesize_scored_harmony_note
    from ..dry_ownership import OWNER_SCHEMA

    bp = project.blueprint
    sr = credential.get("sample_rate")
    if type(sr) is not int or not 16000 <= sr <= 48000:
        raise ValueError("Unsupported Harmony sample rate")
    if any(section.locked for section in bp.sections):
        raise ValueError("A locked section prevents this master remix")

    named = {spec.name: spec for spec in bp.tracks_mix}
    solo = any(spec.solo for spec in bp.tracks_mix)
    for track in ("harmony", "vocal"):
        spec = named.get(track)
        if spec is None or spec.role != track or not (spec.solo if solo else not spec.mute):
            raise ValueError("Harmony needs the existing audible lead and Harmony tracks")
    if len(named) != len(bp.tracks_mix):
        raise ValueError("Ambiguous Harmony track")

    total_beats = bp.total_bars() * bp.beats_per_bar()
    if not 0 < total_beats <= 600:
        raise ValueError("Harmony score exceeds the local edit budget")
    quarter_seconds = 60. / max(48, int(bp.bpm))
    frames = max(256, round(total_beats*quarter_seconds*sr)) + int(.35*sr)
    if not 5 <= len(credential["stems"]) <= 16 or frames*8*len(credential["stems"]) > (128<<20):
        raise ValueError("Harmony source exceeds the local edit budget")

    found = [(sum(x.bars for x in bp.sections[:i])*bp.beats_per_bar(), section)
             for i, section in enumerate(bp.sections) if section.id == section_id]
    if len(found) != 1:
        raise ValueError("Expected one current Harmony section")
    offset, section = found[0]
    chosen = section.track_notes.get("harmony")
    if (not chosen or len(chosen) != 1 or any(
            named[track].active_sections and not ({section.id, section.kind} & set(named[track].active_sections))
            for track in ("harmony", "vocal"))):
        raise ValueError("This Harmony pilot needs exactly one active scored note in the section")
    event = chosen[0]
    beat, span, pitch = event.get("beat"), event.get("duration"), event.get("pitch")
    if (type(beat) not in (float, int) or type(span) not in (float, int)
            or not 0 <= beat < section.bars*bp.beats_per_bar()
            or not 0 < span <= section.bars*bp.beats_per_bar()-beat
            or type(pitch) is not int or not 40 <= pitch <= 76):
        raise ValueError("Invalid authored Harmony note")
    start = round((offset+beat)*quarter_seconds*sr)
    end = start + round(sr*quarter_seconds*span)
    take_start, take_end = window(bp, section_id, sr, frames)
    count = end-start
    take_count = take_end-take_start
    if (not take_start <= start < end <= take_end or not round(.35*sr) <= count <= 2*sr
            or take_count*8+4096 > (8<<20)):
        raise ValueError("Harmony note or retained clip exceeds the local edit budget")

    with store.stable_audio_snapshot(project) as (current, audio):
        if current.render_manifests.get("audio") != credential:
            raise ValueError("Harmony source snapshot changed")
        index = read_active_index(audio, credential, expected_tracks=credential["stems"])
        if index.version != OWNER_SCHEMA or "vocal" not in index.tracks:
            raise ValueError("Harmony requires verified local dry ownership")
        proof = DryEditSource.capture(current, credential, "harmony", index)
        takes = index.mutable_metadata().get("takes", {})
        if digest not in takes.get("vocal:"+section_id, ()) or any(
                key.startswith("harmony:") and row for key, row in takes.items()):
            raise ValueError("The retained take is not a usable source for this Harmony edit")
        leaf = index.tracks["harmony"]
        with open_leaves(audio, index, (leaf,)) as read:
            harmony = read(leaf, frames*8+4096)
        clip = read_owned_take(audio, index, digest, limit=take_count*8+4096)

    def read_float(raw, full_count, first, length):
        with sf.SoundFile(io.BytesIO(raw)) as handle:
            if (handle.format != "WAV" or handle.subtype != "FLOAT" or handle.channels != 2
                    or handle.samplerate != sr or handle.frames != full_count):
                raise ValueError("Harmony source format does not match the current owned audio")
            handle.seek(first)
            wave = handle.read(length, dtype="float32", always_2d=True)
        if wave.shape != (length, 2) or not np.isfinite(wave).all():
            raise ValueError("Invalid physical Harmony input samples")
        return wave

    dry = read_float(harmony, frames, 0, frames)
    take = read_float(clip, take_count, start-take_start, count)
    generated = _synthesize_scored_harmony_note(take, sr, pitch)
    # The helper has already faded by w; add the fixed adjacent samples by
    # (1-w) only inside the edit. Repeating cannot accumulate old edit edges.
    margin = round(.012*sr)
    anchor = (.5+.5*np.cos(np.linspace(0., np.pi, margin)))[:, None]
    if start:
        generated[:margin] += anchor*dry[start-1]
    if end < frames:
        generated[-margin:] += anchor[::-1]*dry[end]
    if not np.isfinite(generated).all() or np.abs(generated).max() > 1:
        raise ValueError("Invalid Harmony splice amplitude")
    patch = generated.astype(np.float32)
    slot = dry[start:end]
    if np.array_equal(slot.view(np.uint32), patch.view(np.uint32)):
        raise ValueError("Harmony is already at the requested note")
    slot[:] = patch
    return dict(samples=dry, track="harmony", ownership=proof,
                retained_harmony=_RetainedHarmonyWitness(proof))


def read_dry(root, cred, track, key="", take=0):
    from .remix import _dry_inputs, _read
    import json
    with _dry_inputs(root, cred) as (dry, _, _, owned, audio):
        if owned is not None:
            data, meta = _read_pinned_track(audio, owned, track, key, take)
            return sf.read(io.BytesIO(data), dtype="float32", always_2d=True)[0], meta
        index=_read(dry,"index.json",1<<20)
        if sha256_bytes(index)!=cred["dry_digest"]:
            raise ValueError("Dry index changed")
        meta=json.loads(index)
        require_legacy_index(meta)
        if track not in meta["files"] or not re.fullmatch(r"[\w-]+",track):
            raise ValueError("未知录音轨")
        digest=meta["files"][track]
        name=track+".wav"
        if take:
            row=meta.get("takes",{}).get(key,[])
            if not 1<=take<=len(row) or not re.fullmatch("[a-f0-9]{64}",row[take-1]):
                raise ValueError("未找到该遍录音")
            digest=row[take-1]
            name="take_"+digest+".wav"
        data=_read(dry,name,512<<20)
        if sha256_bytes(data)!=digest:
            raise ValueError("Dry SHA-256 mismatch")
        return sf.read(io.BytesIO(data),dtype="float32",always_2d=True)[0],meta
