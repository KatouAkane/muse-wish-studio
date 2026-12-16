"""Quarter-note score clock shared by MV, recording and Flow Video Director."""
import io
import numpy as np
import soundfile as sf
from scipy.signal import find_peaks
from ..dry_ownership import active_owner_version, open_leaves, require_legacy_index
from ..safe_fs import safe_read_bytes, sha256_bytes


def impacts(raw):
    x, sr = sf.read(io.BytesIO(raw), dtype="float32", always_2d=True)
    hop = round(sr * .005)
    power = np.mean(x[:len(x)//hop*hop].reshape(-1, hop*x.shape[1])**2, axis=1)
    if not len(power) or power.max() < 1e-10:
        return []
    rise = np.maximum(0, np.diff(np.sqrt(power), prepend=0))
    peaks = find_peaks(np.r_[0, rise, 0], distance=14, height=.085*rise.max())[0]-1
    return [round(int(i)*hop*1000/sr) for i in peaks]


def storyboard(bp, root=None, credential=None, *, owned_audio=None):
    beats, cuts, words, bars = [], [], [], []
    sections = []
    unit = 60000 / bp.bpm
    ms = lambda q: round(q*unit)
    meter = bp.beats_per_bar()
    compound = bp.time_sig == "6/8"
    cursor = 0
    for sec in bp.sections:
        first_beat = len(beats)
        end = cursor + sec.bars*meter
        cuts.append(dict(id=sec.id, start_ms=ms(cursor), end_ms=ms(end), energy=sec.energy,
                         motion="快切" if sec.energy >= .72 else "慢推" if sec.energy >= .42 else "呼吸定格"))
        for bar in range(sec.bars):
            pos = cursor + bar*meter
            chord = next((c for c in sec.chords if c.get("bar") == bar), {})
            bars.append(dict(bar=len(bars)+1, ms=ms(pos), chord=chord.get("symbol","")))
            for i in range(6 if compound else meter):
                accent = "strong" if not i else "secondary" if (compound and i==3 or meter==4 and i==2) else "weak"
                beats.append(dict(bar=len(bars), beat=i+1, ms=ms(pos+i/(2 if compound else 1)), accent=accent))
        # Keep the legacy flat arrays and expose the same beat heads by section.
        sections.append(dict(id=sec.id, bars=sec.bars, beats=beats[first_beat:],
                             lyrics_lines=list(sec.lyrics_lines)))
        from ..readings import phonetics
        from ..prosody_guard import tokenize_multilingual_line
        line_ids=[]
        for i,line in enumerate(sec.lyrics_lines):
            line_ids.extend([i]*len(tokenize_multilingual_line(line,bp.language_mode.split("_")[0])))
        for i,t in enumerate(sec.lyric_tokens):
            q = cursor+t.beat_start
            words.append(dict(start_ms=ms(q), end_ms=ms(q+t.duration_beats), text=t.text,
                              reading=phonetics(t), pitch=t.midi_pitch,
                              line=line_ids[i] if i<len(line_ids) else None,
                              lang=t.lang, section=sec.id))
        cursor = end
    peaks = set()
    if owned_audio is not None:
        audio, index = owned_audio
        if active_owner_version(credential or {}) != index.version or index.version is None:
            raise ValueError("Storyboard requires a verified active dry owner index")
        leaves = [index.tracks[name] for name in ("drums", "bass") if name in index.tracks]
        with open_leaves(audio, index, leaves) as read:
            for leaf in leaves:
                peaks.update(impacts(read(leaf)))
    elif root and credential and credential.get("dry_digest"):
        if active_owner_version(credential) is not None:
            raise ValueError("Versioned storyboard requires pinned audio ownership")
        import json
        index = safe_read_bytes(root, "dry/index.json", max_bytes=1<<20)
        if sha256_bytes(index) != credential["dry_digest"]:
            raise ValueError("Dry index changed")
        meta = json.loads(index)
        require_legacy_index(meta)
        files = meta["files"]
        for name in ("drums", "bass"):
            if name in files:
                data = safe_read_bytes(root, "dry/"+name+".wav", max_bytes=512<<20)
                if sha256_bytes(data) != files[name]:
                    raise ValueError("Dry track changed")
                peaks.update(impacts(data))
    for cut in cuts:
        cut["climax"] = cut["energy"] == max(c["energy"] for c in cuts)
    return dict(schema="MuseWish/beat-grid/1", title=bp.title, key=bp.key_root+" "+bp.scale_mode,
                bpm=bp.bpm, time_sig=bp.time_sig, sections=sections, bars=bars, beats=beats, section_cuts=cuts,
                impact_peaks_ms=sorted(peaks), words=words, duration_ms=ms(cursor))
