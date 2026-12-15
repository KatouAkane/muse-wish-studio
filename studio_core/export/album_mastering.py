"""Bounded-memory EP publication. All indices refer to the continuous PCM clock."""
import hashlib
import io
import json
import math
import re
import uuid
import wave
import zipfile
from datetime import datetime
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly
from ..audio.offline_synth import true_peak_4x, encode_stereo_wav
from ..audio_qa_gate import measure_integrated_lufs
from ..job_progress import report, begin_publication
from ..safe_fs import directory_session, open_session_file, write_session_file, replace_session_entry, sha256_bytes

RATE=44100
LIMIT=10**(-1.03/20)


def signature(cert):
    body={k:v for k,v in cert.items() if k!="signature_sha256"}
    return sha256_bytes(json.dumps(body,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode())


def slug(s):
    return re.sub(r"[^\w-]+","_",s.strip())[:48] or "MuseWish"


def calibrate(x,sr,target):
    from scipy.ndimage import maximum_filter1d, gaussian_filter1d
    level=measure_integrated_lufs(x,sr)
    if level<=-69:
        raise ValueError("静音曲目无法校准")
    for _ in range(5):
        x=x*10**((target-level)/20)
        peak=true_peak_4x(x)
        if peak>LIMIT:
            # Stereo-linked lookahead limiter with a smoothed 10 ms hold.
            env=maximum_filter1d(np.max(np.abs(x),axis=1),max(3,round(sr*.012)))
            gain=np.minimum(1,LIMIT/np.maximum(env,1e-9))
            x*=gaussian_filter1d(gain,max(1,sr*.001))[:,None]
            x*=min(1,LIMIT/max(true_peak_4x(x),1e-8))
        level=measure_integrated_lufs(x,sr)
        if abs(level-target)<.06:
            break
    if abs(level-target)>.25:
        raise ValueError("无法在真峰值上限内完成响度校准，请降低目标响度")
    return x


def cue_index(frame):
    ticks=round(frame*75/RATE)
    return f"{ticks//4500:02d}:{ticks//75%60:02d}:{ticks%75:02d}"


def clean(text):
    return re.sub(r'["\x00-\x1f]'," ",text).strip()[:100]


def blend(a,b):
    t=np.linspace(0,np.pi/2,len(a))[:,None]
    x=a*np.cos(t)+b*np.sin(t)
    peak=true_peak_4x(x)
    if peak>LIMIT:
        from scipy.ndimage import maximum_filter1d, gaussian_filter1d
        env=maximum_filter1d(np.abs(x).max(axis=1),1201)
        x*=gaussian_filter1d(np.minimum(1,LIMIT/np.maximum(1e-9,env)),100)[:,None]
        x*=min(1,LIMIT/max(true_peak_4x(x),1e-8))
    return x


def build_album(root, sources, title, producer, target=-14., natural=False, gap=2., crossfade=None):
    """sources contain immutable verified master loaders, not user paths."""
    if not 2<=len(sources)<=12 or not -24<=target<=-9 or not .5<=gap<=4 or (
            crossfade is not None and not 0<=crossfade<=6):
        raise ValueError("专辑曲数或衔接参数越界")
    uid=uuid.uuid4().hex[:10]
    name=f"alb_{datetime.now():%Y%m%d_%H%M%S}_{slug(title)}_{uid}"
    tmp=".building_"+uid
    with directory_session(root) as parent, parent.directory(("_albums",),create=True) as albums:
        identity=None
        try:
            with albums.new_directory(tmp) as dest:
                identity=dest.identity
                _write(dest,sources,clean(title),clean(producer),target,natural,gap,crossfade)
            begin_publication()
            replace_session_entry(albums,tmp,name,directory=True,replace=False,expected=identity)
            identity=None
        finally:
            if identity is not None:
                albums.remove(tmp,expected=identity,recursive=True)
    return name


def _write(dest,sources,title,producer,target,natural,gap,crossfade):
    overlap=round((crossfade or 0)*RATE)
    silence=round(gap*RATE) if crossfade is None else 0
    cue=[f'PERFORMER "{producer}"',f'TITLE "{title}"','FILE "album_continuous.wav" WAVE']
    tracks=[]
    hashes={}
    cert=dict(schema="MuseWish/album/1",title=title,producer=producer,tracks=tracks,target_lufs=target,
              gap_frames=silence,overlap_frames=overlap,files_sha256=hashes,sample_rate=RATE)
    def put(name,data):
        write_session_file(dest,name,lambda f:f.write(data))
        hashes[name]=sha256_bytes(data)

    def continuous(f):
        tail=None
        cursor=0
        top=max(s["energy"] for s in sources)
        with wave.open(f,"wb") as out:
            out.setparams((2,2,RATE,0,"NONE","NONE"))
            for i,s in enumerate(sources,1):
                report(.78*(i-1)/len(sources),f"校准 {i:02d} / {len(sources)}")
                raw=s["load"]()
                x,sr=sf.read(io.BytesIO(raw),always_2d=True)
                if sr!=RATE:
                    g=math.gcd(sr,RATE)
                    x=resample_poly(x,RATE//g,sr//g,axis=0)
                if len(x)<=2*overlap:
                    raise ValueError("交叉淡化超过曲长的一半")
                level=target-min(1.5,max(0,(top-s["energy"])*3)) if natural else target
                original=measure_integrated_lufs(x,RATE)
                x=calibrate(x,RATE,level)
                name=f"{i:02d}_{slug(s['title'])}.wav"
                data=encode_stereo_wav(x,RATE)
                put(name,data)
                y=np.frombuffer(data,offset=44,dtype="<i2").reshape(-1,2)/32768.
                peak=20*math.log10(max(true_peak_4x(y),1e-10))
                if peak>-1:
                    raise ValueError("分曲真峰值超限")
                if i>1 and silence:
                    out.writeframesraw(bytes(4*silence))
                    cursor+=silence
                cue.extend([f"  TRACK {i:02d} AUDIO",f'    TITLE "{clean(s["title"])}"',
                            f'    PERFORMER "{producer}"',f"    INDEX 01 {cue_index(cursor)}"])
                tracks.append(dict(title=clean(s["title"]),project_id=s["id"],file=name,start_frame=cursor,
                    original_lufs=original,target_lufs=level,lufs=measure_integrated_lufs(y,RATE),
                    dbtp=round(peak,4),source_sha256=sha256_bytes(raw),
                    **{k:s["credential"].get(k,[]) for k in ("acoustic_sample_packs","neural_model_checkpoints")}))
                if tail is not None:
                    out.writeframesraw(encode_stereo_wav(blend(tail,y[:overlap]),RATE)[44:])
                end=len(y)-(overlap if i<len(sources) else 0)
                out.writeframesraw(memoryview(data)[44+(4*overlap if tail is not None else 0):44+4*end])
                tail=y[end:].copy() if overlap else None
                cursor+=end
                del raw,x,data,y
    audio="album_continuous.wav"
    write_session_file(dest,audio,continuous)
    h=hashlib.sha256()
    peak=0.
    with open_session_file(dest,audio) as f:
        h.update(f.read(44))
        tail=b""
        while block:=f.read(1<<21):
            report(.8,"复测连续母带真峰值")
            h.update(block)
            samples=np.frombuffer(tail+block,dtype="<i2").reshape(-1,2)/32768.
            peak=max(peak,true_peak_4x(samples))
            tail=block[-128:]
    if peak>10**(-1/20):
        raise ValueError("曲间真峰值超限，请调整衔接")
    cert["continuous_dbtp"]=round(20*math.log10(peak),4)
    hashes[audio]=h.hexdigest()
    put("album.cue",("\r\n".join(cue)+"\r\n").encode("utf-8-sig"))
    cert["signature_sha256"]=signature(cert)
    certificate=json.dumps(cert,ensure_ascii=False,indent=2).encode()
    write_session_file(dest,"ALBUM_PROVENANCE.json",lambda f:f.write(certificate))

    def package(f):
        with zipfile.ZipFile(f,"w") as z:
            z.writestr("ALBUM_PROVENANCE.json",certificate)
            for i,(file,digest) in enumerate(hashes.items()):
                check=hashlib.sha256()
                with open_session_file(dest,file) as src,z.open(file,"w",force_zip64=True) as dst:
                    while block:=src.read(1<<20):
                        report(.83+.16*i/len(hashes),"核验并打包专辑")
                        check.update(block)
                        dst.write(block)
                if check.hexdigest()!=digest:
                    raise ValueError("专辑文件摘要变化")
    write_session_file(dest,"album.zip",package)
