"""Optional system encoder. Generated filter graphs never contain user text or paths."""
import io
import math
import re
import subprocess
import soundfile as sf

from ..audio.offline_synth import encode_stereo_wav
from ..safe_fs import safe_write_bytes_atomic
from ..job_progress import report, on_cancel, begin_publication
from .album_mastering import calibrate
from . import ffmpeg_local


def text(value):
    return re.sub(r"[\x00-\x1f{}\\\u200d\u20e3\u2600-\u27ff\ufe0f\U0001f000-\U0001ffff]","",str(value))


def lines(grid):
    rows=[]
    for w in grid["words"]:
        if (not rows or rows[-1][-1]["section"]!=w["section"] or rows[-1][-1].get("line")!=w.get("line")
            or w.get("line") is None and (len(rows[-1])>=10 or w["start_ms"]-rows[-1][-1]["end_ms"]>350)):
            rows.append([])
        rows[-1].append(w)
    return rows


def stamp(ms):
    t=round(ms/10)
    return f"{t//360000}:{t//6000%60:02}:{t//100%60:02}.{t%100:02}"


def captions(grid,template,readings):
    portrait=template=="portrait"
    width,height=(1080,1920) if portrait else (1920,1080)
    x,y={"vinyl":(1360,495),"portrait":(540,1050),"art":(960,860)}[template]
    out=[f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Main,Microsoft YaHei,60,&H00BCEBE8,&H00A89D99,&H00271A11,&H90000000,0,0,0,0,100,100,2,0,1,2,0,5,0,0,0,1
[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text"""]
    def add(a,b,xx,yy,size,s):
        out.append(f"Dialogue: 0,{stamp(a)},{stamp(b)},Main,,0,0,0,,{{\\pos({xx},{yy})\\fs{size}}}"+s)
    duration=grid["duration_ms"]
    add(0,duration,width//2,80,34,text(f"{grid['title']}    /    {grid['key']}    /    {grid['bpm']} BPM"))
    for i,bar in enumerate(grid["bars"]):
        end=grid["bars"][i+1]["ms"] if i+1<len(grid["bars"]) else duration
        add(bar["ms"],end,width-115,145,36,text(bar["chord"]))
    rows=lines(grid)
    for i,row in enumerate(rows):
        a,b=row[0]["start_ms"],row[-1]["end_ms"]
        def word(w):
            return text(w["text"])+(" " if w["lang"]=="en" else "")
        lyric=""
        for j,w in enumerate(row):
            stop=row[j+1]["start_ms"] if j+1<len(row) else b
            lyric+="{\\kf"+str(max(1,round((stop-w["start_ms"])/10)))+"}"+word(w)
        size=min(66,1400//max(1,len("".join(map(word,row)))))
        add(a,b,x,y,size,lyric)
        if readings:
            add(a,b,x,y-75,29," ".join(text(w["reading"]) for w in row))
        if i+1<len(rows):
            add(a,b,x,y+94,36,"".join(map(word,rows[i+1])))
    return "\n".join(out)


def command(exe,codec,template,uhd,cover,duration):
    if codec not in ("h264_nvenc","libx264") or template not in ("vinyl","art","portrait"):
        raise ValueError("Unsupported encoder or template")
    w,h=(1080,1920) if template=="portrait" else ((3840,2160) if uhd else (1920,1080))
    args=[exe,"-nostdin","-loglevel","error","-progress","pipe:2","-i","master.wav"]
    if cover and template!="vinyl":
        args.extend(["-i","cover.png"])
        base=(f"[1:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
              f"zoompan=z='1.05-0.05*cos(on/170)':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':"
              f"d={math.ceil(duration*60)+1}:s={w}x{h}:fps=60,")
        base+=("gblur=sigma=55,eq=brightness=-0.35," if template=="portrait" else
               "drawbox=x=0:y=ih*0.69:w=iw:h=ih*0.31:color=black@0.55:t=fill,")
    else:
        base=f"color=c=0x12222c:s={w}x{h}:r=60,"
    if template=="vinyl":
        base+=("drawbox=x=iw*0.36:y=ih*0.21:w=iw*0.006:h=ih*0.33:color=white@0.75:t=fill,")
    graph=base+"format=yuv420p[base];"
    if template=="vinyl":
        n=round(h*.62)
        graph+=(f"nullsrc=s={n}x{n}:r=1,format=rgba,geq="
                "r='18+6*sin(hypot(X-W/2,Y-H/2))':g='if(lt(hypot(X-W/2,Y-H/2),W/6),130+30*X/W,30)':"
                "b='if(lt(hypot(X-W/2,Y-H/2),W/6),140,36)':a='if(lt(hypot(X-W/2,Y-H/2),W/2),255,0)',"
                "trim=end_frame=1,loop=loop=-1:size=1:start=0,settb=1/60,setpts=N,rotate=1.2*t:c=none[disc];"
                "[base][disc]overlay=W*0.22-w/2:H*0.47-h/2[plate];")
    else:
        graph+="[base]null[plate];"
    graph+=(f"[0:a]showfreqs=s={w//2}x{h//8}:mode=bar:ascale=sqrt:fscale=log:averaging=6:rate=60:"
            "colors=0x68c6bb,split[l][r];[l]hflip[left];[left][r]hstack[spectrum];"
            "[plate][spectrum]overlay=0:H-h:shortest=1,ass=lyrics.ass,format=yuv420p[v]")
    return args+["-filter_complex",graph,"-map","[v]","-map","0:a","-t",f"{duration:.6f}",
                 "-c:v",codec,"-preset","p4" if codec=="h264_nvenc" else "veryfast",
                 "-c:a","alac","-movflags","frag_keyframe+empty_moov","-f","mp4","pipe:1"]


def encode(folder,raw,grid,template,uhd,readings,cover,output,*,selection=None):
    chosen = selection if selection is not None else ffmpeg_local.select()
    if chosen is None:
        raise ValueError("未检测到 FFmpeg")
    with ffmpeg_local.launch(chosen) as spawn:
        return _encode(folder,raw,grid,template,uhd,readings,cover,output,chosen,spawn)


def _encode(folder,raw,grid,template,uhd,readings,cover,output,chosen,spawn):
    exe = str(chosen.path)
    x,sr=sf.read(io.BytesIO(raw),always_2d=True)
    duration=len(x)/sr
    safe_write_bytes_atomic(folder,"master.wav",encode_stereo_wav(calibrate(x,sr,-14),sr))
    safe_write_bytes_atomic(folder,"lyrics.ass",captions(grid,template,readings).encode("utf-8-sig"))
    if cover:
        safe_write_bytes_atomic(folder,"cover.png",cover)
    codecs = ["libx264"]
    nvenc = "h264_nvenc" in chosen.codecs
    if chosen.sha256 is None:
        probe = subprocess.run([exe,"-hide_banner","-encoders"], cwd=folder, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10, **spawn)
        nvenc = b"h264_nvenc" in probe.stdout
    if nvenc:
        codecs.insert(0,"h264_nvenc")
    for codec in codecs:
        report(.05,"编码 "+codec)
        output.seek(0)
        output.truncate()
        args=command(exe,codec,template,uhd,bool(cover),duration)
        with subprocess.Popen(args,cwd=folder,stdin=subprocess.DEVNULL,stdout=output,stderr=subprocess.PIPE,**spawn) as proc:
            try:
                with on_cancel(proc.kill):
                    for line in proc.stderr:
                        if re.fullmatch(rb"out_time_us=\d+",line.strip()):
                            report(.05+.93*int(line.split(b"=")[1])/1e6/duration,"编码 "+codec)
                    if proc.wait()==0:
                        begin_publication()
                        return
            finally:
                if proc.poll() is None:
                    proc.kill()
    raise ValueError("系统 FFmpeg 压片失败，请检查 H.264、ALAC、libass 和频谱滤镜支持")
