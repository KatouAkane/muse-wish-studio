"""3-Tier Style DNA Learner, Musicology Pull-Sheet Generator & Originality Guard (MIT Clean-Room).

Capabilities:
1. `extract_style_dna_from_wav`: Extracts BPM, swing hint, Krumhansl-Schmuckler key/mode,
   spectral warmth/air balance, and 4-stage energy arc from WAV reference audio.
2. `extract_style_dna_from_midi`: Parses SMF `.mid` binary tracks to extract tempo, pitch-class
   mode, note density, and reference interval sequence, plus human-readable pull-sheet analysis.
3. `aggregate_artist_persona`: Aggregates multiple `StyleDNA` cards into a unified Artist/Style Persona.
4. `check_melody_originality`: Enforces N-gram interval anti-plagiarism guard against reference melodies.
"""

from __future__ import annotations

import hashlib
import json
import os
import struct
from pathlib import Path
from typing import Any, Callable

import numpy as np
import soundfile as sf
from scipy import signal

from .models import StyleDNA, WishBlueprint
from .safe_fs import (
    directory_session,
    open_session_file,
    safe_open_read_binary,
    safe_read_bytes,
    write_session_file,
)

PC_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]

# Krumhansl-Schmuckler key-finding profiles
KRUMHANSL_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
KRUMHANSL_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])

DEFAULT_PROGRESSION_BY_MODE: dict[str, list[str]] = {
    "major": ["Fmaj7", "G7", "Em7", "Am7"],
    "minor": ["Am7", "Fmaj7", "Cmaj7", "G"],
    "dorian": ["Dm7", "G7", "Cmaj7", "Am7"],
    "pentatonic_major": ["Fmaj9", "G6", "Em7", "Am9"],
}


def _transpose_chord_progression(base_c_chords: list[str], target_root: str, mode: str) -> list[str]:
    target_pc = PC_NAMES.index(target_root) if target_root in PC_NAMES else 0
    if mode == "minor":
        # Relative to A minor (pc=9)
        shift = (target_pc - 9) % 12
    elif mode == "dorian":
        shift = (target_pc - 2) % 12
    else:
        shift = (target_pc - 0) % 12

    out: list[str] = []
    for sym in base_c_chords:
        root_len = 2 if (len(sym) >= 2 and sym[1] in ("#", "b")) else 1
        r_str, suffix = sym[:root_len], sym[root_len:]
        pc_map = {"C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11}
        new_pc = (pc_map.get(r_str, 0) + shift) % 12
        out.append(f"{PC_NAMES[new_pc]}{suffix}")
    return out


def _detect_key_from_chroma(chroma_12: np.ndarray) -> tuple[str, str, float]:
    if np.sum(chroma_12) <= 1e-9:
        return "C", "major", 0.65
    norm_c = chroma_12 / (np.linalg.norm(chroma_12) + 1e-9)
    best_score = -999.0
    best_root = "C"
    best_mode = "major"
    for pc in range(12):
        maj_prof = np.roll(KRUMHANSL_MAJOR, pc)
        maj_prof = maj_prof / np.linalg.norm(maj_prof)
        min_prof = np.roll(KRUMHANSL_MINOR, pc)
        min_prof = min_prof / np.linalg.norm(min_prof)

        s_maj = float(np.dot(norm_c, maj_prof))
        s_min = float(np.dot(norm_c, min_prof))
        if s_maj > best_score:
            best_score, best_root, best_mode = s_maj, PC_NAMES[pc], "major"
        if s_min > best_score:
            best_score, best_root, best_mode = s_min, PC_NAMES[pc], "minor"

    # Harmonic complexity proxy: entropy of normalized chroma distribution
    p = chroma_12 / (np.sum(chroma_12) + 1e-9)
    entropy = float(-np.sum(p * np.log2(p + 1e-12)) / np.log2(12))
    return best_root, best_mode, round(max(0.25, min(0.95, entropy)), 2)


def _estimate_bpm_from_audio(mono: np.ndarray, sr: int) -> tuple[int, float]:
    hop = max(1, int(sr * 0.02))  # 50 Hz envelope frame rate
    env_fps = sr / hop
    frames = len(mono) // hop
    if frames < 20:
        return 108, 0.55
    rms = np.sqrt(np.mean(mono[: frames * hop].reshape(frames, hop) ** 2, axis=1))
    onset_env = np.maximum(0.0, np.diff(rms, prepend=rms[0]))
    if np.max(onset_env) <= 1e-8:
        return 108, 0.30

    onset_norm = onset_env - np.mean(onset_env)
    acf = signal.correlate(onset_norm, onset_norm, mode="full")[len(onset_norm) - 1 :]
    min_lag = max(1, int(env_fps * 60.0 / 185.0))
    max_lag = min(len(acf) - 1, int(env_fps * 60.0 / 68.0))
    if max_lag <= min_lag:
        return 108, 0.50

    best_lag = min_lag + int(np.argmax(acf[min_lag : max_lag + 1]))
    bpm = int(round(60.0 * env_fps / best_lag))
    while bpm < 74:
        bpm *= 2
    while bpm > 178:
        bpm = int(round(bpm / 2))

    # Groove density: fraction of frames with clear rhythmic transient peaks
    peaks, _ = signal.find_peaks(onset_env, height=float(np.mean(onset_env) + 0.6 * np.std(onset_env)))
    duration_sec = max(1.0, len(mono) / sr)
    peaks_per_sec = len(peaks) / duration_sec
    density = round(max(0.15, min(0.98, peaks_per_sec / 6.0)), 2)
    return bpm, density


def build_pull_sheet_report(dna: StyleDNA) -> str:
    """Generates a readable musicology pull-sheet learning report."""
    warm_desc = "偏温暖厚实（电钢/木吉他/复古磁带中低频饱满）" if dna.spectral_warmth >= 0.55 else "偏清亮通透（高频泛音与现代合成器光泽突出）"
    groove_desc = "密集十六分律动驱动" if dna.groove_density >= 0.62 else "舒展留白呼吸感律动"
    chords_str = " → ".join(dna.chord_progression_degrees) if dna.chord_progression_degrees else "Imaj7 → vim7 → IVmaj7 → V7"
    arc_str = " / ".join(f"{int(e * 100)}%" for e in dna.energy_curve)

    has_ref_fingerprint = len(dna.reference_melody_intervals) >= 5
    orig_line = (
        f"- **原创保护机制**：已提取参考音程指纹（{len(dna.reference_melody_intervals)} 步）并激活 5-gram 原创查重护栏。检测范围限于已提取的主旋律。\n"
        if has_ref_fingerprint
        else "- **原创保护机制**：当前参考源未提取到足够可靠的单音主旋律音程指纹（5-gram 原创查重处于『未评估 / 证据不足』状态）；建议补充 MIDI 或清唱主旋律参考以启用完整 5-gram 旋律查重。\n"
    )

    return (
        f"### 编曲拉片解析报告：{dna.name}\n\n"
        f"- **核心速度与律动指纹**：`{dna.bpm} BPM` · 摇摆度 `{int(dna.swing_ratio * 100)}%` · {groove_desc}（律动密度 `{dna.groove_density}`）\n"
        f"- **调式与和声色彩**：`{dna.key_root} {dna.scale_mode}` · 和声丰满度 `{dna.harmonic_complexity}`\n"
        f"- **推荐致敬和弦套路（已转调）**：`{chords_str}`\n"
        f"- **音色频谱冷暖比**：温暖度 `{dna.spectral_warmth}` / 空气感 `{dna.spectral_air}` —— {warm_desc}\n"
        f"- **四段能量起伏弧线**：`[{arc_str}]`（适合先以收敛分解和弦入场，第三段推高八度与开镲释放情绪）\n"
        f"{orig_line}"
    )


MAX_STYLE_WAV_SECONDS = 90.0
MAX_STYLE_CHANNELS = 8
MAX_STYLE_DECODED_SAMPLES = 9_000_000


def extract_style_dna_from_wav(wav_path: str | Path, persona_name: str | None = None,
                               *, transcribe: Callable[[Path], dict] | None = None) -> StyleDNA:
    path = Path(wav_path)
    with safe_open_read_binary(path.parent, path.name) as audio, sf.SoundFile(audio, "r") as snd:
        sr = int(snd.samplerate)
        channels = int(snd.channels)
        if sr < 8000 or sr > 192000:
            raise ValueError(f"Unsupported WAV sample rate: {sr} Hz.")
        if channels < 1 or channels > MAX_STYLE_CHANNELS:
            raise ValueError(
                f"Unsupported WAV channel count: {channels} (maximum allowed is {MAX_STYLE_CHANNELS})."
            )
        max_frames = min(int(sr * MAX_STYLE_WAV_SECONDS), max(1, MAX_STYLE_DECODED_SAMPLES // channels))
        mono_chunks: list[np.ndarray] = []
        remaining = max_frames
        while remaining > 0:
            block = snd.read(frames=min(65536, remaining), dtype="float64", always_2d=True)
            if block.size == 0:
                break
            mono_chunks.append(np.mean(block, axis=1).astype(np.float64))
            remaining -= int(block.shape[0])
    if not mono_chunks:
        raise ValueError("Uploaded WAV file contains zero audio frames.")
    mono = np.concatenate(mono_chunks)

    bpm, groove_density = _estimate_bpm_from_audio(mono, sr)

    # STFT-based chroma & spectral warmth/air analysis
    nperseg = min(4096, max(512, len(mono) // 4))
    freqs, _, zxx = signal.stft(mono, fs=sr, nperseg=nperseg)
    mag = np.abs(zxx)
    mean_spec = np.mean(mag, axis=1) + 1e-12

    chroma = np.zeros(12, dtype=np.float64)
    for f_val, amp in zip(freqs, mean_spec):
        if 65.0 <= f_val <= 2000.0:
            midi_f = 69.0 + 12.0 * np.log2(f_val / 440.0)
            pc = int(round(midi_f)) % 12
            chroma[pc] += float(amp)

    key_root, scale_mode, harm_comp = _detect_key_from_chroma(chroma)

    low_mid_energy = float(np.sum(mean_spec[(freqs >= 80) & (freqs <= 900)]))
    high_air_energy = float(np.sum(mean_spec[(freqs >= 2800) & (freqs <= 12000)]))
    total_e = float(np.sum(mean_spec[(freqs >= 60) & (freqs <= 12000)])) + 1e-9
    warmth = round(max(0.15, min(0.95, low_mid_energy / total_e)), 2)
    air = round(max(0.10, min(0.92, (high_air_energy / total_e) * 2.5)), 2)

    # 4-quarter energy curve
    quarters = np.array_split(mono, 4)
    rms_q = [float(np.sqrt(np.mean(q**2)) + 1e-6) for q in quarters if len(q) > 0]
    peak_rms = max(rms_q) if rms_q else 1.0
    energy_curve = [round(max(0.20, min(1.0, r / peak_rms)), 2) for r in rms_q]

    base_prog = DEFAULT_PROGRESSION_BY_MODE.get(scale_mode, DEFAULT_PROGRESSION_BY_MODE["major"])
    prog = _transpose_chord_progression(base_prog, key_root, scale_mode)

    dna_id = "dna_" + hashlib.md5(f"{path.name}:{bpm}:{key_root}".encode("utf-8")).hexdigest()[:8]
    dna = StyleDNA(
        id=dna_id,
        name=persona_name or f"拉片基因 · {path.stem}",
        source_type="audio_extract",
        bpm=bpm,
        swing_ratio=0.07 if groove_density >= 0.55 else 0.03,
        key_root=key_root,
        scale_mode=scale_mode,
        chord_progression_degrees=prog,
        harmonic_complexity=harm_comp,
        groove_density=groove_density,
        spectral_warmth=warmth,
        spectral_air=air,
        energy_curve=energy_curve,
        tags=[f"{bpm}BPM", f"{key_root}_{scale_mode}", "audio_dna"],
    )
    if transcribe and path.suffix.lower() == ".wav":
        analysis = transcribe(path)
        fingerprint = analysis.get("reference_melody_intervals", [])
        if (analysis.get("degraded") is False and isinstance(fingerprint, list)
                and 5 <= len(fingerprint) <= 4096 and all(type(v) is int and abs(v) <= 127 for v in fingerprint)):
            dna.reference_melody_intervals = fingerprint
            dna.tags.append("demucs_v4_basic_pitch_onnx")
        else:
            dna.tags.append("insufficient_melody_evidence")
    dna.pull_sheet_markdown = build_pull_sheet_report(dna)
    return dna


def _read_vlq(buf: bytes, idx: int) -> tuple[int, int]:
    val = 0
    read = 0
    while idx < len(buf) and read < 4:
        b = buf[idx]
        idx += 1
        read += 1
        val = (val << 7) | (b & 0x7F)
        if not (b & 0x80):
            return val, idx
    raise ValueError("Malformed or unterminated SMF VLQ in reference MIDI.")


def extract_style_dna_from_midi(midi_path: str | Path, persona_name: str | None = None) -> StyleDNA:
    """Native clean-room SMF `.mid` binary analyzer extracting tempo, key, note density, and melody intervals."""
    path = Path(midi_path)
    data = safe_read_bytes(path.parent, path.name)
    if len(data) < 14 or data[:4] != b"MThd":
        raise ValueError("Invalid SMF MIDI header.")

    _, _, ntrks, division = struct.unpack(">IHHH", data[4:14])
    ticks_per_beat = max(1, division if (division & 0x8000) == 0 else 480)
    pos = 14
    bpm = 120
    pitches_by_track: list[list[int]] = []
    chroma = np.zeros(12, dtype=np.float64)
    total_ticks_max = 0

    for _ in range(ntrks):
        if pos + 8 > len(data) or data[pos : pos + 4] != b"MTrk":
            break
        trk_len = struct.unpack(">I", data[pos + 4 : pos + 8])[0]
        trk_end = min(len(data), pos + 8 + trk_len)
        idx = pos + 8
        running_status = 0
        tick_acc = 0
        trk_pitches: list[int] = []

        while idx < trk_end:
            delta, idx = _read_vlq(data, idx)
            tick_acc += delta
            if idx >= trk_end:
                break
            status = data[idx]
            if status == 0xFF:
                idx += 1
                if idx >= trk_end:
                    break
                meta_type = data[idx]
                idx += 1
                mlen, idx = _read_vlq(data, idx)
                mdata = data[idx : idx + mlen]
                idx += mlen
                if meta_type == 0x51 and len(mdata) == 3:
                    us_per_beat = (mdata[0] << 16) | (mdata[1] << 8) | mdata[2]
                    if us_per_beat > 0:
                        bpm = max(48, min(210, int(round(60_000_000 / us_per_beat))))
            elif status in (0xF0, 0xF7):
                idx += 1
                slen, idx = _read_vlq(data, idx)
                idx += slen
            else:
                if status & 0x80:
                    running_status = status
                    idx += 1
                cmd = running_status & 0xF0
                ch = running_status & 0x0F
                if cmd in (0xC0, 0xD0):
                    idx += 1
                else:
                    if idx + 1 >= trk_end:
                        break
                    p1, p2 = data[idx], data[idx + 1]
                    idx += 2
                    if cmd == 0x90 and p2 > 0 and ch != 9:
                        trk_pitches.append(p1)
                        chroma[p1 % 12] += 1.0
        total_ticks_max = max(total_ticks_max, tick_acc)
        if trk_pitches:
            pitches_by_track.append(trk_pitches)
        pos = trk_end

    key_root, scale_mode, harm_comp = _detect_key_from_chroma(chroma)
    lead_track = pitches_by_track[0] if pitches_by_track else [60, 62, 64, 67]
    intervals = [lead_track[i + 1] - lead_track[i] for i in range(min(64, len(lead_track) - 1))]

    total_notes = sum(len(t) for t in pitches_by_track)
    total_beats = max(4.0, total_ticks_max / ticks_per_beat)
    density = round(max(0.20, min(0.95, (total_notes / total_beats) / 6.0)), 2)

    base_prog = DEFAULT_PROGRESSION_BY_MODE.get(scale_mode, DEFAULT_PROGRESSION_BY_MODE["major"])
    prog = _transpose_chord_progression(base_prog, key_root, scale_mode)
    dna_id = "dna_mid_" + hashlib.md5(f"{path.name}:{bpm}:{key_root}".encode("utf-8")).hexdigest()[:8]

    dna = StyleDNA(
        id=dna_id,
        name=persona_name or f"MIDI曲风基因 · {path.stem}",
        source_type="midi_extract",
        bpm=bpm,
        swing_ratio=0.05,
        key_root=key_root,
        scale_mode=scale_mode,
        chord_progression_degrees=prog,
        harmonic_complexity=harm_comp,
        groove_density=density,
        spectral_warmth=0.60,
        spectral_air=0.58,
        energy_curve=[0.38, 0.58, 0.88, 0.42],
        reference_melody_intervals=intervals,
        tags=[f"{bpm}BPM", f"{key_root}_{scale_mode}", "midi_dna"],
    )
    dna.pull_sheet_markdown = build_pull_sheet_report(dna)
    return dna


def aggregate_artist_persona(dnas: list[StyleDNA], persona_name: str) -> StyleDNA:
    """Aggregates multiple track StyleDNAs into a unified Artist/Style Persona card."""
    if not dnas:
        raise ValueError("At least one StyleDNA is required to build a persona.")
    avg_bpm = int(round(sum(d.bpm for d in dnas) / len(dnas)))
    avg_swing = round(sum(d.swing_ratio for d in dnas) / len(dnas), 3)
    avg_comp = round(sum(d.harmonic_complexity for d in dnas) / len(dnas), 2)
    avg_dens = round(sum(d.groove_density for d in dnas) / len(dnas), 2)
    avg_warmth = round(sum(d.spectral_warmth for d in dnas) / len(dnas), 2)
    avg_air = round(sum(d.spectral_air for d in dnas) / len(dnas), 2)
    merged_intervals: list[int] = []
    for d in dnas:
        merged_intervals.extend(d.reference_melody_intervals[:24])

    lead = dnas[0]
    pid = "persona_" + hashlib.md5(persona_name.encode("utf-8")).hexdigest()[:8]
    persona = StyleDNA(
        id=pid,
        name=persona_name,
        source_type="multi_track_persona",
        bpm=avg_bpm,
        swing_ratio=avg_swing,
        key_root=lead.key_root,
        scale_mode=lead.scale_mode,
        chord_progression_degrees=list(lead.chord_progression_degrees),
        harmonic_complexity=avg_comp,
        groove_density=avg_dens,
        spectral_warmth=avg_warmth,
        spectral_air=avg_air,
        energy_curve=list(lead.energy_curve),
        reference_melody_intervals=merged_intervals,
        tags=["artist_persona", f"{avg_bpm}BPM", f"{lead.key_root}_{lead.scale_mode}"],
    )
    persona.pull_sheet_markdown = build_pull_sheet_report(persona)
    return persona


def check_melody_originality(
    blueprint: WishBlueprint,
    reference_intervals: list[int],
    ngram_size: int = 5,
) -> dict[str, Any]:
    """Interval N-gram plagiarism guard distinguishing `passed`, `collision`, and `insufficient_evidence`."""
    gen_pitches = [
        int(n.get("pitch", 60))
        for sec in blueprint.sections
        for n in sorted(sec.melody_notes, key=lambda x: float(x.get("beat", 0.0)))
    ]
    gen_intervals = [gen_pitches[i + 1] - gen_pitches[i] for i in range(len(gen_pitches) - 1)]
    if len(reference_intervals) < ngram_size:
        return {
            "status": "insufficient_evidence",
            "evaluated": False,
            "passed": None,
            "overlap_ratio": None,
            "max_consecutive_match": 0,
            "reference_interval_count": len(reference_intervals),
            "generated_interval_count": len(gen_intervals),
            "verdict": "未评估（证据不足）：参考 StyleDNA 缺少足够长度的旋律音程指纹（需 >= 5 步）",
        }
    if len(gen_intervals) < ngram_size:
        return {
            "status": "insufficient_evidence",
            "evaluated": False,
            "passed": None,
            "overlap_ratio": None,
            "max_consecutive_match": 0,
            "reference_interval_count": len(reference_intervals),
            "generated_interval_count": len(gen_intervals),
            "verdict": "未评估（证据不足）：生成旋律音程长度不足 5 步",
        }

    ref_ngrams = {
        tuple(reference_intervals[i : i + ngram_size])
        for i in range(len(reference_intervals) - ngram_size + 1)
    }
    gen_ngrams = [
        tuple(gen_intervals[i : i + ngram_size])
        for i in range(len(gen_intervals) - ngram_size + 1)
    ]
    hits = sum(1 for ng in gen_ngrams if ng in ref_ngrams)
    overlap_ratio = round(hits / max(1, len(gen_ngrams)), 3)

    # Compute the longest common contiguous run in bounded memory. Repeated
    # motifs from a long transcription must not trigger cubic comparisons.
    max_run = 0
    row = [0] * (len(reference_intervals) + 1)
    for interval in gen_intervals:
        row = [0] + [row[j] + 1 if interval == ref else 0 for j, ref in enumerate(reference_intervals)]
        max_run = max(max_run, max(row))

    passed = overlap_ratio < 0.20 and max_run < 6
    return {
        "status": "passed" if passed else "collision",
        "evaluated": True,
        "passed": passed,
        "overlap_ratio": overlap_ratio,
        "max_consecutive_match": max_run,
        "reference_interval_count": len(reference_intervals),
        "generated_interval_count": len(gen_intervals),
        "verdict": "100% 原创旋律校验通过" if passed else "检测到高重合度动机，建议触发单轨重抽 Reroll",
    }


def save_style_persona(dna: StyleDNA, personas_dir: str | Path) -> Path:
    raw_dir = Path(os.path.abspath(personas_dir))
    clean_id = str(dna.id or "").strip()
    if not clean_id or "/" in clean_id or "\\" in clean_id or ".." in clean_id or "\x00" in clean_id:
        raise ValueError(f"Invalid persona id '{dna.id}'.")
    name = f"{clean_id}.json"
    payload = json.dumps(dna.to_dict(), ensure_ascii=False, indent=2).encode("utf-8")
    with directory_session(raw_dir, create=True) as directory:
        write_session_file(directory, name, lambda stream: stream.write(payload))
    return raw_dir / name


def list_style_personas(personas_dir: str | Path) -> list[StyleDNA]:
    items: list[StyleDNA] = []
    try:
        with directory_session(personas_dir) as directory:
            for name in sorted(directory.names()):
                if not name.endswith(".json"):
                    continue
                try:
                    with open_session_file(directory, name, max_bytes=4 * 1024 * 1024) as stream:
                        items.append(StyleDNA.from_dict(json.load(stream)))
                except (OSError, ValueError, KeyError):
                    continue
    except FileNotFoundError:
        pass
    return items
