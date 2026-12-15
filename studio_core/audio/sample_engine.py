"""Bounded SFZ subset. No includes, macros, absolute paths or external decoders."""
from collections import Counter
from functools import lru_cache
import io
import hashlib
import json
from pathlib import Path
import re

import numpy as np
from scipy import signal
import soundfile as sf

import os
from ..safe_fs import assert_safe_descendant, resolve_data_root, safe_read_bytes, safe_read_text, is_reparse_or_symlink

ROOT = Path(__file__).resolve().parents[2]
BANK = ROOT / "packs/samples"
USER = Path(os.environ.get("MUSEWISH_MODELS_DIR") or (resolve_data_root(ROOT) / ".phase2_models")) / "Samples"
ALIASES = {"guzheng":"guzheng","silk_pluck":"guzheng","koto_sakura_pluck":"guzheng",
           "erhu_lead":"erhu_bowed","violin_solo":"erhu_bowed",
           "bamboo_dizi":"flute_dizi","concert_flute":"flute_dizi","dizi_bamboo_flute":"flute_dizi",
           "electric_piano":"rhodes_ep","rhodes_ep":"rhodes_ep","citypop_sax":"brass_sax",
           "warm_french_horn":"brass_sax","jazz_muted_trumpet":"brass_sax",
           "alto_sax_lead":"brass_sax","muted_trumpet_lead":"brass_sax",
           "warm_piano": "piano", "bright_piano_guitar": "piano",
           "acoustic_guitar_pad": "guitar", "fingerstyle_pluck": "guitar",
           "funky_bass": "bass", "driving_pick_bass": "bass",
           "silk_strings": "strings", "tight_rock_kit": "drums", "rnb_pocket": "drums"}


def key_number(value):
    m = re.fullmatch(r"([a-gA-G])([b#]?)(-?\d)", str(value))
    if not m:
        return int(value)
    return 12*(int(m[3])+1)+"C D EF G A B".index(m[1].upper())+{"":0, "#":1, "b":-1}[m[2]]


def parse_sfz(text):
    defaults, group, regions = {}, {}, []
    path = ""
    parts = re.split(r"<(\w+)>", re.sub(r"//[^\n]*", "", text))
    for tag, chunk in zip(parts[1::2], parts[2::2]):
        fields = {k:v.strip().strip('"') for k,v in re.findall(r"(\w+)\s*=\s*(.*?)(?=\s+\w+\s*=|$)", chunk, re.S)}
        if tag == "control":
            path = fields.get("default_path","")
        elif tag == "global":
            defaults, group = fields, {}
        elif tag == "group":
            group = fields
        elif tag == "region":
            r = {**defaults, **group, **fields}
            filename = (path+r["sample"]).replace("\\","/")
            if ":" in filename or filename.startswith("/") or ".." in filename.split("/") or not filename.lower().endswith((".wav",".flac")):
                raise ValueError("Unsafe SFZ sample path")
            out = {"sample": filename, "loop_mode": r.get("loop_mode","no_loop")}
            for k, default in (("lovel",0),("hivel",127),("seq_length",1),("seq_position",1),
                               ("group",0),("off_by",0),("loop_start",0),("loop_end",-1)):
                out[k] = int(r.get(k,default))
            for k, default in (("lokey",0),("hikey",127),("pitch_keycenter",60)):
                out[k] = key_number(r.get(k,r.get("key",default)))
            if out["seq_length"] < 1 or not 0 <= out["pitch_keycenter"] <= 127:
                raise ValueError("Invalid region")
            regions.append(out)
    return regions


def scan(root):
    if not root.is_dir() or is_reparse_or_symlink(root):
        return
    for folder, dirs, files in root.walk():
        dirs[:] = sorted(d for d in dirs if not is_reparse_or_symlink(folder/d))
        for f in sorted(files):
            if f.lower().endswith(".sfz"):
                yield folder/f


@lru_cache(maxsize=96)
def decode(folder, name, stamp):
    data = safe_read_bytes(folder, name, max_bytes=25_000_000)
    with sf.SoundFile(io.BytesIO(data)) as audio:
        if audio.channels > 2 or audio.frames > 4_000_000 or not 8000 <= audio.samplerate <= 192000:
            raise ValueError("Sample too large")
        x = audio.read(always_2d=True).mean(axis=1)
        if len(x) < 8 or not np.isfinite(x).all():
            raise ValueError("Invalid audio")
        return x, audio.samplerate, hashlib.sha256(data).hexdigest()


def transpose(x, ratio, count, region):
    if ratio > 1.01:
        x = signal.sosfilt(signal.butter(6, .89/ratio, output="sos"), x)
    start, end = region["loop_start"], region["loop_end"]+1 or len(x)
    pos = np.arange(count)*ratio
    if region["loop_mode"] in ("loop_sustain","loop_continuous") and 0 <= start < end-8 <= len(x)-8:
        fade = min(320, (end-start)//4)
        x = x.copy()
        a = np.linspace(0,1,fade)
        x[end-fade:end] = x[end-fade:end]*(1-a)+x[start:start+fade]*a
        # Cubic interpolation reads two samples past the integer position.
        x = np.concatenate((x[:end], x[start+fade:start+fade+3]))
        after = pos >= end
        pos[after] = start+fade+(pos[after]-end)%(end-start-fade)
    # Catmull-Rom interpolation after band limiting.
    idx = np.minimum(pos.astype(int), len(x))
    t = np.minimum(1.,pos-idx)
    padded = np.pad(x, (1,4))
    a,b,c,d = (padded[idx+i] for i in range(4))
    y = b+.5*t*(c-a+t*(2*a-5*b+4*c-d+t*(3*(b-c)+d-a)))
    size = min(480, count//4)
    if size:
        y[-size:] *= np.linspace(1,0,size)
    return y


class SampleEngine:
    def __init__(self, roots=(BANK, USER)):
        self.maps, self.seq = {}, Counter()
        self.used = {}
        self.sources = {}
        for root in roots:
            for file in scan(root):
                try:
                    assert_safe_descendant(ROOT if root == BANK else root,file)
                    raw = safe_read_bytes(root,file.relative_to(root),max_bytes=524288)
                    regions = parse_sfz(raw.decode("utf-8-sig"))
                    self.sources[file.stem] = hashlib.sha256(raw).hexdigest()
                    self.maps[file.stem] = (file.parent,regions)
                except (ValueError, RuntimeError, OSError, KeyError):
                    continue

    def select(self, inst, key, velocity):
        name = inst if inst in self.maps else ALIASES.get(inst,inst)
        folder, regions = self.maps.get(name,(None,()))
        seq = self.seq[inst,key]
        self.seq[inst,key] += 1
        for r in regions:
            if (r["lokey"] <= key <= r["hikey"] and r["lovel"] <= velocity <= r["hivel"]
                    and seq % r["seq_length"]+1 == r["seq_position"]):
                return folder, r
        return None, None

    def play(self, inst, key, velocity, sr, count=None):
        folder,r = self.select(inst,key,velocity)
        if r is None:
            return None, None
        try:
            p = assert_safe_descendant(folder,folder/r["sample"])
            x,rate,digest = decode(folder,r["sample"],p.stat().st_mtime_ns)
            name = inst if inst in self.maps else ALIASES.get(inst,inst)
            if (name,digest) not in self.used:
                license_id = "CC0-1.0" if folder.is_relative_to(BANK) else "NOASSERTION"
                if license_id=="NOASSERTION":
                    try:
                        value = safe_read_text(folder,name+".license",max_bytes=80).strip()
                        if value in ("MIT","Apache-2.0","CC0-1.0"):
                            license_id = value
                    except (ValueError,OSError):
                        pass
                self.used[name,digest] = dict(name=name,license=license_id,sha256=digest,
                                              sfz_sha256=self.sources[name],sample=Path(r["sample"]).name)
            ratio = rate/sr * 2**((key-r["pitch_keycenter"])/12)
            out = transpose(x, ratio, count or min(sr*6,int(len(x)/ratio)),r)
            return out,r
        except (ValueError, RuntimeError, OSError):
            return None,None


def choke(active, group, start, sr):
    """Shorten prior voices before summing. Keep other drum tails intact."""
    if not group:
        return
    for offset, hit, off_by in active:
        if off_by == group and offset <= start < offset+len(hit):
            tail = hit[start-offset:]
            n = min(len(tail),round(sr*.008))
            tail[:n] *= np.linspace(1,0,n)
            tail[n:] = 0


LABELS = {"guzheng":"越南筝 Đàn tranh","erhu_bowed":"独奏小提琴 · 揉弦",
          "flute_dizi":"长笛 · 揉音","brass_sax":"次中音萨克斯","rhodes_ep":"FM 电钢 · DX7 音色",
          "strings":"大提琴组","piano":"三角钢琴","guitar":"古典吉他","bass":"电贝斯","drums":"原声鼓组"}


def inventory():
    rows = []
    for root in (BANK,USER):
        engine = SampleEngine((root,))
        for name,(folder,regions) in engine.maps.items():
            try:
                files = sorted({r["sample"] for r in regions})
                size = len(safe_read_bytes(folder,name+".sfz",max_bytes=524288))
                digest = hashlib.sha256(engine.sources[name].encode())
                for file in files:
                    raw = safe_read_bytes(folder,file,max_bytes=25_000_000)
                    size += len(raw)
                    digest.update(hashlib.sha256(raw).digest())
                license_id = "CC0-1.0" if root==BANK else "NOASSERTION"
                if root==USER and (folder/(name+".license")).exists():
                    value = safe_read_text(folder,name+".license",max_bytes=80).strip()
                    if value in ("CC0-1.0","MIT","Apache-2.0"):
                        license_id = value
                rows.append(dict(name=name,builtin=root==BANK,label=LABELS.get(name,name) if root==BANK else name,
                                 instruments=sorted({name,*(k for k,v in ALIASES.items() if v==name)}),
                                 regions=len(regions),bytes=size,license=license_id,
                                 sfz_sha256=engine.sources[name],sha256=digest.hexdigest()))
            except (OSError,RuntimeError,ValueError):
                continue
    return rows


def preview(name,builtin):
    engine = SampleEngine((BANK if builtin else USER,))
    if name not in engine.maps or not engine.maps[name][1]:
        raise ValueError("Unknown pack")
    rows = engine.maps[name][1]
    key = 36 if name=="drums" else 60
    region = min(rows,key=lambda r:max(0,r["lokey"]-key,key-r["hikey"]))
    key = max(region["lokey"], min(region["hikey"],key))
    y,_ = engine.play(name,key,max(region["lovel"],min(region["hivel"],88)),44100,66150)
    if y is None:
        raise ValueError("No playable sample")
    stream = io.BytesIO()
    sf.write(stream,y*.65,44100,format="WAV",subtype="PCM_16")
    return stream.getvalue()


@lru_cache(maxsize=1)
def manifest():
    return json.loads(safe_read_text(BANK,"manifest.json",max_bytes=500000))
