"""Quarter-note score clock shared by MV, recording and Flow Video Director."""
from __future__ import annotations

import io
import math
import numpy as np
import soundfile as sf
from scipy.signal import find_peaks
from ..dry_ownership import active_owner_version, open_leaves, require_legacy_index
from ..safe_fs import safe_read_bytes, sha256_bytes

BEAT_GRID_V1_SCHEMA = "MuseWish/beat-grid/1"
BEAT_GRID_V2_SCHEMA = "musewish-beat-grid/2"


def _finite_number(value, *, minimum: float | None = None, maximum: float | None = None,
                   strict_min: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Expected a finite number")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError("Expected a finite number")
    if minimum is not None and (num <= minimum if strict_min else num < minimum):
        raise ValueError("Numeric value below lower bound")
    if maximum is not None and num > maximum:
        raise ValueError("Numeric value above upper bound")
    return num


def _v2_timing_fields(beats: list[dict], bars: list[dict], cuts: list[dict],
                      duration_ms: int, sample_rate_hz: int) -> dict:
    if type(sample_rate_hz) is not int or not 8000 <= sample_rate_hz <= 192000:
        raise ValueError("Invalid beat grid sample_rate_hz")
    beat_times_ms = sorted(int(b["ms"]) for b in beats)
    beat_times_sec = [round(t / 1000.0, 6) for t in beat_times_ms]
    beat_ms_set = set(beat_times_ms)
    downbeat_ms = sorted({int(bar["ms"]) for bar in bars if int(bar["ms"]) in beat_ms_set})
    section_ms = {int(cut["start_ms"]) for cut in cuts if int(cut["start_ms"]) in beat_ms_set}
    strong_cut_ms = sorted(set(downbeat_ms) | section_ms)
    downbeat_times_sec = [round(t / 1000.0, 6) for t in downbeat_ms]
    return dict(
        schema_version=BEAT_GRID_V2_SCHEMA,
        sample_rate_hz=sample_rate_hz,
        duration_sec=round(duration_ms / 1000.0, 6),
        beat_times_sec=beat_times_sec,
        beat_times_ms=beat_times_ms,
        downbeat_times_sec=downbeat_times_sec,
        strong_cut_ms=strong_cut_ms,
    )


def build_beat_grid_v2(*, bpm: float, duration_sec: float, sample_rate_hz: int = 48000,
                       beats_per_bar: int = 4, section_boundaries_sec: list[float] | None = None,
                       title: str = "") -> dict:
    """Build a deterministic 48kHz millisecond beat-grid v2 document for Flow Video Director."""
    bpm_val = _finite_number(bpm, minimum=20.0, maximum=300.0)
    dur_val = _finite_number(duration_sec, minimum=0.2, maximum=3600.0)
    if type(sample_rate_hz) is not int or sample_rate_hz not in (44100, 48000):
        raise ValueError("Expected sample_rate_hz to be 44100 or 48000")
    if type(beats_per_bar) is not int or not 1 <= beats_per_bar <= 12:
        raise ValueError("Expected integer beats_per_bar in 1..12")
    if type(title) is not str or "\0" in title or len(title) > 256:
        raise ValueError("Invalid beat grid title")

    duration_ms = round(dur_val * 1000.0)
    unit_ms = 60000.0 / bpm_val
    beats, bars = [], []
    k = 0
    while True:
        t_ms = round(k * unit_ms)
        if t_ms >= duration_ms:
            break
        bar_idx, beat_in_bar = divmod(k, beats_per_bar)
        if beat_in_bar == 0:
            bars.append(dict(bar=bar_idx + 1, ms=t_ms, chord=""))
            accent = "strong"
        elif beats_per_bar == 4 and beat_in_bar == 2:
            accent = "secondary"
        else:
            accent = "weak"
        beats.append(dict(bar=bar_idx + 1, beat=beat_in_bar + 1, ms=t_ms, accent=accent))
        k += 1
    if not beats:
        raise ValueError("Duration too short to contain any beat")

    beat_times_ms = [b["ms"] for b in beats]
    beat_times_sec = [round(t / 1000.0, 6) for t in beat_times_ms]
    downbeat_ms = [bar["ms"] for bar in bars]
    strong_set = set(downbeat_ms)

    cut_starts = [0]
    if section_boundaries_sec is not None:
        if type(section_boundaries_sec) is not list or len(section_boundaries_sec) > 256:
            raise ValueError("Invalid section_boundaries_sec")
        for raw_sec in section_boundaries_sec:
            sec_val = _finite_number(raw_sec, minimum=0.0, maximum=dur_val)
            raw_ms = round(sec_val * 1000.0)
            if raw_ms >= duration_ms:
                continue
            snapped = min(beat_times_ms, key=lambda b: (abs(b - raw_ms), b))
            strong_set.add(snapped)
            if snapped > 0:
                cut_starts.append(snapped)
    cut_starts = sorted(set(cut_starts))
    cuts = []
    for idx, start_ms in enumerate(cut_starts):
        end_ms = cut_starts[idx + 1] if idx + 1 < len(cut_starts) else duration_ms
        if end_ms > start_ms:
            cuts.append(dict(id=f"sec_{idx + 1}", start_ms=start_ms, end_ms=end_ms,
                             energy=0.8, motion="快切", climax=(idx == 0)))

    strong_cut_ms = sorted(strong_set)
    downbeat_times_sec = [round(t / 1000.0, 6) for t in downbeat_ms]
    return dict(
        schema=BEAT_GRID_V1_SCHEMA,
        schema_version=BEAT_GRID_V2_SCHEMA,
        sample_rate_hz=sample_rate_hz,
        title=title.strip(),
        key="",
        bpm=round(bpm_val, 6),
        time_sig=f"{beats_per_bar}/4",
        duration_ms=duration_ms,
        duration_sec=round(duration_ms / 1000.0, 6),
        beat_times_sec=beat_times_sec,
        beat_times_ms=beat_times_ms,
        downbeat_times_sec=downbeat_times_sec,
        strong_cut_ms=strong_cut_ms,
        sections=[],
        bars=bars,
        beats=beats,
        section_cuts=cuts,
        impact_peaks_ms=[],
        words=[],
    )


def validate_beat_grid_v2(grid: dict, *, expected_sample_rate_hz: int | None = None) -> dict:
    """Validate the frozen cross-repo musewish-beat-grid/2 wire invariants."""
    if type(grid) is not dict:
        raise ValueError("Expected beat grid object")
    if grid.get("schema_version") != BEAT_GRID_V2_SCHEMA:
        raise ValueError("Expected schema_version musewish-beat-grid/2")
    sr = grid.get("sample_rate_hz")
    if type(sr) is not int or not 8000 <= sr <= 192000:
        raise ValueError("Invalid beat grid sample_rate_hz")
    if expected_sample_rate_hz is not None and sr != expected_sample_rate_hz:
        raise ValueError(f"Expected beat grid sample_rate_hz={expected_sample_rate_hz}")
    _finite_number(grid.get("bpm"), minimum=20.0, maximum=300.0)
    dur_sec = _finite_number(grid.get("duration_sec"), minimum=0.0, strict_min=True, maximum=3600.0)
    dur_ms_cap = round(dur_sec * 1000.0)

    beat_sec = grid.get("beat_times_sec")
    beat_ms = grid.get("beat_times_ms")
    down_sec = grid.get("downbeat_times_sec")
    strong_ms = grid.get("strong_cut_ms")
    if (type(beat_sec) is not list or type(beat_ms) is not list or not beat_sec
            or len(beat_sec) != len(beat_ms)):
        raise ValueError("beat_times_sec and beat_times_ms must be non-empty equal-length lists")
    if type(down_sec) is not list or type(strong_ms) is not list:
        raise ValueError("downbeat_times_sec and strong_cut_ms must be lists")

    parsed_sec = [_finite_number(t, minimum=0.0) for t in beat_sec]
    if any(type(m) is not int or m < 0 for m in beat_ms):
        raise ValueError("beat_times_ms must contain non-negative integers")
    if any(beat_ms[i] > beat_ms[i + 1] for i in range(len(beat_ms) - 1)):
        raise ValueError("beat_times_ms must be sorted non-decreasing")
    if beat_ms[-1] > dur_ms_cap:
        raise ValueError("beat_times_ms exceeds duration_sec")
    if beat_ms != [round(t * 1000.0) for t in parsed_sec]:
        raise ValueError("beat_times_ms must equal [round(t * 1000) for t in beat_times_sec]")

    parsed_down = [_finite_number(t, minimum=0.0) for t in down_sec]
    if any(parsed_down[i] > parsed_down[i + 1] for i in range(len(parsed_down) - 1)):
        raise ValueError("downbeat_times_sec must be sorted non-decreasing")
    if parsed_down and round(parsed_down[-1] * 1000.0) > dur_ms_cap:
        raise ValueError("downbeat_times_sec exceeds duration_sec")
    if any(type(m) is not int or m < 0 for m in strong_ms):
        raise ValueError("strong_cut_ms must contain non-negative integers")
    if any(strong_ms[i] >= strong_ms[i + 1] for i in range(len(strong_ms) - 1)):
        raise ValueError("strong_cut_ms must be strictly increasing without duplicates")
    beat_set = set(beat_ms)
    if not set(strong_ms) <= beat_set:
        raise ValueError("strong_cut_ms must be a subset of beat_times_ms")
    return grid


def impacts(raw):
    x, sr = sf.read(io.BytesIO(raw), dtype="float32", always_2d=True)
    hop = round(sr * .005)
    power = np.mean(x[:len(x)//hop*hop].reshape(-1, hop*x.shape[1])**2, axis=1)
    if not len(power) or power.max() < 1e-10:
        return []
    rise = np.maximum(0, np.diff(np.sqrt(power), prepend=0))
    peaks = find_peaks(np.r_[0, rise, 0], distance=14, height=.085*rise.max())[0]-1
    return [round(int(i)*hop*1000/sr) for i in peaks]


def storyboard(bp, root=None, credential=None, *, owned_audio=None, sample_rate_hz: int = 48000):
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
    duration_ms = ms(cursor)
    v2 = _v2_timing_fields(beats, bars, cuts, duration_ms, sample_rate_hz)
    return dict(schema=BEAT_GRID_V1_SCHEMA, **v2, title=bp.title, key=bp.key_root+" "+bp.scale_mode,
                bpm=bp.bpm, time_sig=bp.time_sig, sections=sections, bars=bars, beats=beats, section_cuts=cuts,
                impact_peaks_ms=sorted(peaks), words=words, duration_ms=duration_ms)
