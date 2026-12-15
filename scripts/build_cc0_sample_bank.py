"""Build from pinned CC0 GitHub blobs, or verify the shipped bank entirely offline."""
import argparse
import base64
import hashlib
import io
import json
from pathlib import Path
import sys
import urllib.request

import numpy as np
from scipy.signal import resample_poly
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from studio_core.audio.sample_engine import BANK, ALIASES, parse_sfz
from studio_core.instrument_catalog import GM_DRUM_NOTE_MAP
from studio_core.safe_fs import safe_read_bytes

SOURCES = Path(__file__).with_name("cc0_sources.json")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def raw_audio(source):
    path = ROOT / ".cache/cc0" / source["input"]
    if path.exists():
        data = path.read_bytes()
    else:
        url = f"https://api.github.com/repos/{source['repo']}/git/blobs/{source['blob']}"
        with urllib.request.urlopen(url, timeout=180) as stream:
            data = base64.b64decode(json.load(stream)["content"])
    prefix = data[:source["bytes"]]
    if digest(prefix) != source["sha256"]:
        raise ValueError(source["input"])
    x, sr = sf.read(io.BytesIO(prefix), always_2d=True)
    mono = x[:sr*4].mean(axis=1)
    if sr != 44100:
        mono = resample_poly(mono,44100,sr)
    mono /= max(1e-8, np.max(abs(mono)))
    start = max(0, np.argmax(abs(mono)>.014)-150)
    mono = mono[start:]
    mono[-2205:] *= np.linspace(1,0,2205)
    mono[:40] *= np.linspace(0,1,40)
    wav = io.BytesIO()
    sf.write(wav, mono*.84, 44100, format="WAV", subtype="PCM_16")
    return wav.getvalue()


def build(verify):
    sources = json.loads(SOURCES.read_text())
    records, definitions = [], {}
    for src in sources:
        pack = src["pack"]
        name = src["input"].split(".")[0]+".wav"
        rel = pack+"/"+name
        target = BANK/rel
        if not verify:
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(raw_audio(src))
        raw = safe_read_bytes(BANK, rel, max_bytes=1000000)
        audio, sr = sf.read(io.BytesIO(raw))
        if sr != 44100 or audio.ndim != 1 or np.max(abs(audio)) < .1:
            raise ValueError(rel)
        key = src["key"]
        keys = sorted({s["key"] for s in sources if s["pack"]==pack})
        idx = keys.index(key)
        lo = (key+keys[idx-1])//2+1 if idx else 0
        hi = (key+keys[idx+1])//2 if idx+1<len(keys) else 127
        spec = f"<region> sample={pack}/{name} pitch_keycenter={key} "
        if pack == "drums":
            spec += f"key={key} loop_mode=one_shot"
            if key in (42,46):
                spec += " group=1 off_by=1"
            if key == 42:
                spec += " seq_length=2 seq_position="+("2" if name=="chh2.wav" else "1")
        else:
            spec += f"lokey={lo} hikey={hi}"
            if pack in ("strings","erhu_bowed","flute_dizi","brass_sax"):
                spec += f" loop_mode=loop_continuous loop_start={len(audio)//3} loop_end={len(audio)-4411}"
        definitions.setdefault(pack,[]).append(spec)
        records.append(dict(pack=pack, file=name, license="CC0-1.0", sha256=digest(raw),
                            source=f"https://github.com/{src['repo']}/blob/{src['commit']}/{src['path']}",
                            frames=len(audio), sample_rate=sr, peak=float(max(abs(audio))),
                            rms=round(float(np.mean(audio**2)**.5),6), **parse_sfz(spec)[0]))
    if set(definitions) != {"piano","bass","guitar","strings","drums","guzheng","erhu_bowed","flute_dizi","brass_sax","rhodes_ep"} or not set(GM_DRUM_NOTE_MAP.values()) <= {
            r["pitch_keycenter"] for r in records if r["pack"]=="drums"}:
        raise ValueError("Incomplete sample set")
    assets = {name+".sfz":"\n".join(rows)+"\n" for name,rows in definitions.items()}
    assets["manifest.json"] = json.dumps(dict(license="CC0-1.0", aliases=ALIASES, drums=GM_DRUM_NOTE_MAP,
                                               samples=records),indent=2)+"\n"
    assets["manifest.sha256"] = digest(assets["manifest.json"].encode())+"\n"
    for file, content in assets.items():
        if not verify:
            (BANK/file).write_bytes(content.encode())
        if safe_read_bytes(BANK,file).replace(b"\r\n",b"\n") != content.encode():
            raise ValueError("Bank mismatch: "+file)
    size = sum(p.stat().st_size for p in BANK.rglob("*") if p.is_file())
    if size > 35_000_000 or len(list(BANK.rglob("*.wav"))) != len(records):
        raise ValueError("Unexpected bank contents")
    print(f"CC0-1.0 verified {len(records)} recordings, {size} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    build(parser.parse_args().verify)
