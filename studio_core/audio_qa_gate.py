"""5-Gate Deterministic Audio, Harmony & Trilingual Prosody QA Gate (MIT Clean-Room).

Gates enforced with 0 LLM tokens:
- `G1` Anti-Clipping & True Peak Gate: 4x oversampled inter-sample True Peak (`<= -0.5 dBTP`),
  zero digital clipping runs, finite samples, and low DC offset.
- `G2` Loudness & Dynamic Range Gate: ITU-R BS.1770-4 K-weighted integrated loudness (`LUFS`)
  within healthy musical range `[-26.0, -7.5] LUFS` plus crest factor `>= 4.0 dB`.
- `G3` Strong-Beat Harmonic & Voice-Leading Gate: Melody/bass notes aligned to key scale +
  active bar chord tones (supporting jazz/City Pop secondary dominants) and smooth chord voice leading.
- `G4` Trilingual Prosody & De-AI Cliché Gate: Zero `P0` banned clichés across `zh`/`ja`/`en`
  and trilingual tone/Mora/stress prosody score `>= 80.0`.
- G5 checks pitch accuracy, midrange masking, discontinuities and high-frequency energy.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from .audio.mix_math import levels, power_peak, stereo_energy, stereo_filter
from .audio.offline_synth import canonical_pcm16_info, rbj_high_shelf_sos, rbj_highpass_sos, true_peak_4x
from .lyric_style_linter import lint_lyrics_lines
from .models import QAReport, WishBlueprint, compute_blueprint_hash, strong_beats
from .prosody_guard import NOTE_TO_PC, SCALE_SEMITONES, evaluate_and_align_section
from .wish_composer import parse_chord_symbol
from .safe_fs import safe_open_read_binary


def _load_audio_stereo(audio_or_path: str | Path | np.ndarray, sample_rate: int = 44100) -> tuple[np.ndarray, int]:
    if isinstance(audio_or_path, (str, Path)):
        path = Path(audio_or_path)
        with safe_open_read_binary(path.parent, path.name) as stream:
            # Fast decode only for a canonical, complete stereo PCM16 file.
            # Headers with extra chunks or other formats still use libsndfile.
            fmt = canonical_pcm16_info(stream.read(44))
            if fmt and fmt[1] <= 64 << 20:
                rate, size = fmt
                raw = stream.read(size + 1)
                if len(raw) == size:
                    integers = np.frombuffer(raw, dtype="<i2").reshape(-1, 2)
                    return np.multiply(integers, 1.0 / 32768, dtype=np.float64), rate
            stream.seek(0)
            arr, sr = sf.read(stream, always_2d=True)
        return arr.astype(np.float64, copy=False), int(sr)
    arr = np.asarray(audio_or_path, dtype=np.float64)
    if arr.ndim == 1:
        arr = np.column_stack([arr, arr])
    return arr, int(sample_rate)


def evaluate_g1_true_peak(
    stereo: np.ndarray,
    sr: int,
    max_true_peak_dbtp: float = -0.5,
) -> dict[str, Any]:
    """G1: Checks NaN/Inf, DC offset, digital clipping, and 4x oversampled True Peak (`dBTP`)."""
    measured = levels(stereo)
    if measured is None:
        return {
            "passed": False,
            "score": 0.0,
            "sample_peak_dbfs": 99.0,
            "true_peak_dbtp": 99.0,
            "clipped_samples": int(stereo.size),
            "dc_offset": 1.0,
            "summary": "Audio buffer is empty or contains non-finite NaN/Inf values.",
        }

    sample_peak, clipped_samples, dc_offset = measured
    sample_peak_db = 20.0 * math.log10(max(sample_peak, 1e-12))

    true_peak = true_peak_4x(stereo)
    true_peak_dbtp = 20.0 * math.log10(max(true_peak, 1e-12))

    passed = (
        true_peak_dbtp <= max_true_peak_dbtp
        and clipped_samples == 0
        and dc_offset < 0.02
        and sample_peak > 1e-5
    )

    score = 100.0
    if true_peak_dbtp > max_true_peak_dbtp:
        score -= min(60.0, (true_peak_dbtp - max_true_peak_dbtp) * 25.0 + 15.0)
    if clipped_samples > 0:
        score -= min(50.0, 15.0 + clipped_samples * 0.5)
    if dc_offset >= 0.02:
        score -= 20.0
    if sample_peak <= 1e-5:
        score = 0.0

    return {
        "passed": passed,
        "score": round(max(0.0, score), 1),
        "sample_peak_dbfs": round(sample_peak_db, 2),
        "true_peak_dbtp": round(true_peak_dbtp, 2),
        "ceiling_limit_dbtp": max_true_peak_dbtp,
        "clipped_samples": clipped_samples,
        "dc_offset": round(dc_offset, 5),
        "summary": (
            f"True Peak {true_peak_dbtp:.2f} dBTP <= {max_true_peak_dbtp:.1f} dBTP (clipped={clipped_samples})"
            if passed
            else f"True Peak {true_peak_dbtp:.2f} dBTP or clipping ({clipped_samples}) violated ceiling"
        ),
    }


def measure_integrated_lufs(stereo: np.ndarray, sr: int) -> float:
    """Computes ITU-R BS.1770-4 K-weighted integrated loudness (`LUFS`) across arbitrary sample rates."""
    if stereo.size == 0:
        return -70.0
    # Stage 1: acoustic head-model high-shelf (+4.0 dB at 1681.97 Hz)
    hs = rbj_high_shelf_sos(min(1681.97, 0.44 * sr), 3.9998, sr, slope=1.0)
    # Stage 2: RLB low-frequency weighting high-pass (38.14 Hz, Q=0.5003)
    hp = rbj_highpass_sos(38.135, 0.5003, sr)
    k_sos = np.vstack([hs, hp])
    block_len = int(round(0.400 * sr))
    hop_len = max(1, int(round(0.100 * sr)))
    n_total = len(stereo)

    if n_total < block_len:
        y = stereo_filter(k_sos, stereo)
        mean_sq = float(np.sum(np.mean(y * y, axis=0)))
        return round(-0.691 + 10.0 * math.log10(max(mean_sq, 1e-12)), 2)

    # Sum each 100 ms hop once for standard rates. The fallback preserves
    # the exact 400 ms window where rounding to samples is not divisible by four.
    energy = stereo_energy(k_sos, stereo)
    if block_len == 4 * hop_len:
        hops = energy[:n_total // hop_len * hop_len].reshape(-1, hop_len).sum(axis=1)
        powers = np.convolve(hops, np.ones(4), mode="valid") / block_len
    else:
        powers = np.array([energy[i:i + block_len].mean()
                           for i in range(0, n_total - block_len + 1, hop_len)])
    l_blocks = -0.691 + 10.0 * np.log10(np.maximum(powers, 1e-12))

    # BS.1770-4 absolute gate (-70 LKFS) & relative gate (-10 LU)
    abs_mask = l_blocks > -70.0
    if not np.any(abs_mask):
        return -70.0
    gamma_a = float(np.mean(powers[abs_mask]))
    rel_thresh = -0.691 + 10.0 * math.log10(max(gamma_a, 1e-12)) - 10.0
    rel_mask = abs_mask & (l_blocks > rel_thresh)
    final_power = float(np.mean(powers[rel_mask])) if np.any(rel_mask) else gamma_a
    return round(-0.691 + 10.0 * math.log10(max(final_power, 1e-12)), 2)


def evaluate_g2_loudness_dynamics(
    stereo: np.ndarray,
    sr: int,
    min_lufs: float = -26.0,
    max_lufs: float = -7.5,
    min_crest_db: float = 4.0,
) -> dict[str, Any]:
    """G2: Checks K-weighted integrated LUFS and dynamic range crest factor."""
    if stereo.size == 0:
        return {
            "passed": False,
            "score": 0.0,
            "integrated_lufs": -70.0,
            "rms_dbfs": -90.0,
            "crest_factor_db": 0.0,
            "summary": "Silent/empty buffer.",
        }

    lufs = measure_integrated_lufs(stereo, sr)
    power, peak = power_peak(stereo)
    rms = math.sqrt(power + 1e-16)
    peak += 1e-16
    rms_dbfs = 20.0 * math.log10(rms)
    peak_dbfs = 20.0 * math.log10(peak)
    crest_db = peak_dbfs - rms_dbfs

    lufs_ok = min_lufs <= lufs <= max_lufs
    crest_ok = crest_db >= min_crest_db
    passed = lufs_ok and crest_ok

    score = 100.0
    if lufs < min_lufs:
        score -= min(60.0, (min_lufs - lufs) * 4.0 + 10.0)
    elif lufs > max_lufs:
        score -= min(60.0, (lufs - max_lufs) * 6.0 + 10.0)
    if not crest_ok:
        score -= min(45.0, (min_crest_db - crest_db) * 10.0 + 10.0)

    return {
        "passed": passed,
        "score": round(max(0.0, score), 1),
        "integrated_lufs": lufs,
        "rms_dbfs": round(rms_dbfs, 2),
        "crest_factor_db": round(crest_db, 2),
        "target_lufs_window": [min_lufs, max_lufs],
        "summary": (
            f"Loudness {lufs:.1f} LUFS, Crest {crest_db:.1f} dB (healthy dynamic pocket)"
            if passed
            else f"Loudness {lufs:.1f} LUFS or Crest {crest_db:.1f} dB outside target range"
        ),
    }


def _safe_bar_number(chord_obj: dict[str, Any], fallback_idx: int) -> int:
    raw = chord_obj.get("bar", fallback_idx)
    if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0:
        return raw
    return fallback_idx


def evaluate_g3_harmonic_alignment(blueprint: WishBlueprint) -> dict[str, Any]:
    """G3: Audits strong-beat chord/scale consonance, strong-beat bass chord support vs passing tones, and voice-leading."""
    root_pc = NOTE_TO_PC.get(blueprint.key_root, 0)
    scale_ivs = SCALE_SEMITONES.get(blueprint.scale_mode, SCALE_SEMITONES["major"])
    scale_pcs = {(root_pc + iv) % 12 for iv in scale_ivs}
    beats_per_bar = blueprint.beats_per_bar()

    total_mel = 0
    in_harm_mel = 0
    strong_total = 0
    strong_ok = 0
    bass_total = 0
    bass_ok = 0
    bass_strong_total = 0
    bass_strong_ok = 0
    bass_passing_total = 0
    bass_passing_ok = 0
    voice_leaps: list[float] = []

    strong_beat_positions = strong_beats(blueprint.time_sig)

    for sec in blueprint.sections:
        sec_key_off = int(getattr(sec, "key_offset_semitones", 0))
        sec_scale_pcs = {(root_pc + sec_key_off + iv) % 12 for iv in scale_ivs}
        chord_pcs_by_bar: dict[int, set[int]] = {}
        prev_voicing: list[int] | None = None

        for idx, ch in enumerate(sec.chords):
            b_num = _safe_bar_number(ch, idx)
            c_root, c_ivs = parse_chord_symbol(str(ch.get("symbol", "C")))
            voicing = [int(p) for p in ch.get("midi_voicing", [])]
            bar_pcs = {(c_root + iv) % 12 for iv in c_ivs} | {p % 12 for p in voicing}
            chord_pcs_by_bar[b_num] = bar_pcs
            if voicing and prev_voicing and len(voicing) == len(prev_voicing):
                leap = sum(abs(a - b) for a, b in zip(voicing, prev_voicing)) / len(voicing)
                voice_leaps.append(float(leap))
            if voicing:
                prev_voicing = voicing

        for mn in sec.melody_notes:
            beat = float(mn.get("beat", 0.0))
            bar_i = int(beat // beats_per_bar)
            pc = int(mn.get("pitch", 60)) % 12
            active_chord_pcs = chord_pcs_by_bar.get(bar_i, set())
            allowed_pcs = sec_scale_pcs | active_chord_pcs

            total_mel += 1
            if pc in allowed_pcs:
                in_harm_mel += 1

            beat_in_bar = beat % beats_per_bar
            if any(abs(beat_in_bar - sb) < 0.15 for sb in strong_beat_positions):
                strong_total += 1
                if pc in allowed_pcs:
                    strong_ok += 1

        for bn in sec.bass_notes:
            beat = float(bn.get("beat", 0.0))
            bar_i = int(beat // beats_per_bar)
            pc = int(bn.get("pitch", 36)) % 12
            active_chord_pcs = chord_pcs_by_bar.get(bar_i, set())
            beat_in_bar = beat % beats_per_bar
            is_strong = any(abs(beat_in_bar - sb) < 0.15 for sb in strong_beat_positions)

            bass_total += 1
            if is_strong:
                bass_strong_total += 1
                # Strong-beat bass MUST support active chord tones (fallback to scale if bar has no chord)
                support_pcs = active_chord_pcs if active_chord_pcs else sec_scale_pcs
                if pc in support_pcs:
                    bass_strong_ok += 1
                    bass_ok += 1
            else:
                bass_passing_total += 1
                # Weak-beat bass allows chord tones or diatonic passing tones
                if pc in (active_chord_pcs | sec_scale_pcs):
                    bass_passing_ok += 1
                    bass_ok += 1

    harm_ratio = 1.0 if total_mel == 0 else (in_harm_mel / total_mel)
    strong_ratio = 1.0 if strong_total == 0 else (strong_ok / strong_total)
    bass_present = bass_total > 0
    bass_ratio = 1.0 if not bass_present else (bass_ok / bass_total)
    bass_strong_ratio = (
        1.0
        if not bass_present
        else (bass_strong_ok / bass_strong_total if bass_strong_total > 0 else bass_ratio)
    )
    avg_leap = float(np.mean(voice_leaps)) if voice_leaps else 1.5

    score = (
        harm_ratio * 45.0
        + strong_ratio * 35.0
        + (0.7 * bass_strong_ratio + 0.3 * bass_ratio) * 15.0
        + (5.0 if avg_leap <= 5.5 else max(0.0, 5.0 - (avg_leap - 5.5)))
    )
    bass_passed = (not bass_present) or (bass_strong_ratio >= 0.80 and bass_ratio >= 0.80)
    passed = harm_ratio >= 0.85 and strong_ratio >= 0.80 and bass_passed and avg_leap <= 7.0

    return {
        "passed": passed,
        "score": round(min(100.0, max(0.0, score)), 1),
        "in_harmony_ratio": round(harm_ratio, 3),
        "strong_beat_consonance_ratio": round(strong_ratio, 3),
        "bass_present": bass_present,
        "bass_rule": "strong_beat_chord_support_and_passing_tones" if bass_present else "exempt_no_bass_notes",
        "bass_support_ratio": round(bass_ratio, 3),
        "bass_strong_support_ratio": round(bass_strong_ratio, 3),
        "bass_strong_count": bass_strong_total,
        "bass_passing_count": bass_passing_total,
        "avg_voice_leading_leap_semitones": round(avg_leap, 2),
        "summary": (
            f"Harmony {harm_ratio * 100:.1f}%, strong-beat {strong_ratio * 100:.1f}%, "
            f"bass strong-support {bass_strong_ratio * 100:.1f}% (overall {bass_ratio * 100:.1f}%), "
            f"voice leap {avg_leap:.2f} st"
            if bass_present
            else f"Harmony {harm_ratio * 100:.1f}%, strong-beat {strong_ratio * 100:.1f}%, no bass track, voice leap {avg_leap:.2f} st"
        ),
    }


def evaluate_g4_prosody_and_lyrics(blueprint: WishBlueprint) -> dict[str, Any]:
    """G4: Audits trilingual prosody alignment (zh 4-tone / ja Mora / en stress), real phrase coverage, breath >= 0.5 beat, & cliché linter."""
    if blueprint.vocal_gender == "instrumental":
        return {
            "passed": True,
            "score": 100.0,
            "mode": "instrumental",
            "prosody_score": 100.0,
            "linter_score": 100.0,
            "banned_p0_count": 0,
            "conflict_count": 0,
            "breath_ok": True,
            "breath_issues": [],
            "missing_melody_sections": [],
            "missing_melody_phrases": [],
            "unresolved_ja_readings": [],
            "summary": "Explicit instrumental mode (no vocal lyric conflicts).",
        }

    all_lines = [ln for sec in blueprint.sections for ln in sec.lyrics_lines if str(ln).strip()]
    if not all_lines:
        return {
            "passed": False,
            "score": 0.0,
            "mode": blueprint.language_mode,
            "prosody_score": 0.0,
            "linter_score": 0.0,
            "banned_p0_count": 0,
            "conflict_count": 1,
            "breath_ok": False,
            "breath_issues": [],
            "missing_melody_sections": [],
            "missing_melody_phrases": [],
            "unresolved_ja_readings": [],
            "issues": [],
            "prosody_conflicts": [
                {
                    "reason": "vocal_project_missing_lyrics",
                    "hint": "人声工程缺少任何歌词；仅显式 instrumental 模式可豁免 G4 词曲咬合门禁。",
                }
            ],
            "summary": "Vocal project has no lyrics to evaluate (only explicit instrumental mode is exempt).",
        }

    lint_res = lint_lyrics_lines(all_lines)
    sec_scores: list[float] = []
    total_conflicts = 0
    total_evaluable_tokens = 0
    all_conflicts: list[dict[str, Any]] = []
    all_breath_issues: list[dict[str, Any]] = []
    all_unresolved_ja: list[dict[str, Any]] = []
    missing_melody_sections: list[str] = []
    missing_melody_phrases: list[dict[str, Any]] = []
    unaligned_lyric_sections: list[str] = []

    for sec in blueprint.sections:
        non_empty = [ln for ln in sec.lyrics_lines if str(ln).strip()]
        if not non_empty:
            # Pure instrumental intro/interlude/outro is allowed inside a vocal song
            continue
        # Evaluate strictly on real notes with ZERO synthetic note fabrication
        sec_copy = sec.from_dict(sec.to_dict())
        audit = evaluate_and_align_section(
            sec_copy,
            language_mode=blueprint.language_mode,
            time_sig=blueprint.time_sig,
            allow_synthetic_fill=False,
        )
        sec_scores.append(float(audit["prosody_score"]))
        total_conflicts += int(audit["conflict_count"])
        total_evaluable_tokens += int(audit["token_count"])
        all_conflicts.extend(audit.get("conflicts", []))
        all_breath_issues.extend(audit.get("breath_issues", []))
        all_unresolved_ja.extend(audit.get("unresolved_ja_readings", []))
        sec_missing_phrases = list(audit.get("missing_melody_phrases", []))
        if sec_missing_phrases:
            missing_melody_phrases.extend(sec_missing_phrases)
        if audit.get("missing_melody") or sec_missing_phrases:
            missing_melody_sections.append(sec.id)
        elif not audit.get("evaluable") or int(audit["token_count"]) == 0:
            unaligned_lyric_sections.append(sec.id)

    prosody_avg = float(np.mean(sec_scores)) if sec_scores else 0.0
    breath_ok = len(all_breath_issues) == 0 and len(missing_melody_phrases) == 0
    pairing_ok = (
        total_evaluable_tokens > 0
        and len(missing_melody_sections) == 0
        and len(missing_melody_phrases) == 0
        and len(unaligned_lyric_sections) == 0
    )
    combined_score = round(0.60 * prosody_avg + 0.40 * float(lint_res["score"]), 1)
    passed = (
        pairing_ok
        and breath_ok
        and int(lint_res["p0_count"]) == 0
        and prosody_avg >= 80.0
        and combined_score >= 80.0
    )

    fail_notes: list[str] = []
    if missing_melody_sections:
        fail_notes.append(f"missing_melody_sections={missing_melody_sections}")
    if missing_melody_phrases:
        phrase_tags = [f"{p['section_id']}:line{p['line_number']}" for p in missing_melody_phrases[:8]]
        fail_notes.append(f"missing_melody_phrases={phrase_tags}")
    if unaligned_lyric_sections:
        fail_notes.append(f"unaligned_lyric_sections={unaligned_lyric_sections}")
    if all_breath_issues:
        fail_notes.append(f"breath_violations={len(all_breath_issues)}")
    if all_unresolved_ja:
        fail_notes.append(f"unresolved_ja={len(all_unresolved_ja)}")
    extra_summary = f" [{', '.join(fail_notes)}]" if fail_notes else ""

    return {
        "passed": passed,
        "score": combined_score,
        "mode": blueprint.language_mode,
        "prosody_score": round(prosody_avg, 1),
        "linter_score": float(lint_res["score"]),
        "banned_p0_count": int(lint_res["p0_count"]),
        "conflict_count": total_conflicts,
        "evaluable_token_count": total_evaluable_tokens,
        "breath_ok": breath_ok,
        "breath_issues": all_breath_issues[:8],
        "missing_melody_sections": missing_melody_sections,
        "missing_melody_phrases": missing_melody_phrases[:16],
        "unaligned_lyric_sections": unaligned_lyric_sections,
        "unresolved_ja_readings": all_unresolved_ja[:8],
        "issues": lint_res["issues"][:5],
        "prosody_conflicts": all_conflicts[:8],
        "summary": (
            f"Prosody {prosody_avg:.1f}/100, Style Linter {lint_res['score']:.1f}/100 "
            f"(P0 clichés={lint_res['p0_count']}){extra_summary}"
        ),
    }


def measure_vocal_clarity(blueprint, sr, dry_vocal, stems, *, engine_mode: str = "symbolic_whitebox"):
    """Independent of the master bus. Only verified stems enter this detector."""
    from .audio.vocal_articulation import estimate_pitch
    from scipy import fft
    issues = []
    cents, margin = None, None
    base_root_pc = NOTE_TO_PC.get(blueprint.key_root, 0)
    scale_ivs = SCALE_SEMITONES.get(blueprint.scale_mode, SCALE_SEMITONES["major"])
    scale_samples = 60.0 * sr / max(40, blueprint.bpm)
    spans = []
    sec_bounds = []
    cursor = 0.0
    for sec in blueprint.sections:
        sec_pcs = {(base_root_pc + getattr(sec, "key_offset_semitones", 0) + iv) % 12 for iv in scale_ivs}
        sec_start = round(cursor * scale_samples)
        sec_end = round((cursor + sec.bars * blueprint.beats_per_bar()) * scale_samples)
        sec_bounds.append((sec_start, sec_end, sec_pcs))
        for tok in sec.lyric_tokens:
            a = cursor + tok.beat_start
            spans.append((tok, round(a * scale_samples), round((a + tok.duration_beats) * scale_samples), sec_pcs))
        cursor += sec.bars * blueprint.beats_per_bar()
    if not spans:
        cursor = 0.0
        for sec in blueprint.sections:
            sec_pcs = {(base_root_pc + getattr(sec, "key_offset_semitones", 0) + iv) % 12 for iv in scale_ivs}
            for note in sec.melody_notes:
                start = cursor + note.get("beat", 0)
                spans.append((note, round(start * scale_samples),
                              round((start + note.get("duration", .5)) * scale_samples), sec_pcs))
            cursor += sec.bars * blueprint.beats_per_bar()
    if dry_vocal is not None and spans and blueprint.vocal_gender != "instrumental":
        dry = np.asarray(dry_vocal)
        active = {t.name for t in blueprint.tracks_mix if
                  (t.solo if any(s.solo for s in blueprint.tracks_mix) else not t.mute)}
        errors, centers = [], []
        half = round(.022*sr)
        decim = max(1, sr // 12000)
        is_diffusion_vocal = engine_mode in ("ace_step_1_5","remote_gpu")

        def _scale_cents_error(freq_hz: float, pcs: set[int]) -> float:
            midi_est = 69.0 + 12.0 * math.log2(freq_hz / 440.0)
            return min(abs(((midi_est - pc + 6.0) % 12.0) - 6.0) * 100.0 for pc in pcs)

        for tok, a, b, sec_pcs in spans:
            mid = (a+b)//2
            if mid < half or mid+half > len(dry):
                continue
            frame = dry[mid-half:mid+half:decim].astype(float, copy=False)
            mono_fr = frame.mean(axis=1) if frame.ndim == 2 else frame
            if is_diffusion_vocal and float(np.sqrt(np.mean(mono_fr * mono_fr))) < 0.0035:
                continue
            pitch = estimate_pitch(mono_fr, sr / decim)
            if pitch:
                if is_diffusion_vocal:
                    errors.append(_scale_cents_error(pitch, sec_pcs))
                else:
                    target = tok.midi_pitch if hasattr(tok, "midi_pitch") else tok.get("pitch", 60)
                    errors.append(abs(1200*math.log2(pitch/440)-100*(target-69)))
                centers.append(mid)

        if is_diffusion_vocal and len(centers) < 3 and len(dry) > half * 4:
            default_pcs = {(base_root_pc + iv) % 12 for iv in scale_ivs}
            for probe in np.linspace(half, len(dry) - half - 1, num=min(24, max(4, len(dry) // max(1, half * 4))), dtype=int):
                frame = dry[probe-half:probe+half:decim].astype(float, copy=False)
                mono_fr = frame.mean(axis=1) if frame.ndim == 2 else frame
                if float(np.sqrt(np.mean(mono_fr * mono_fr))) < 0.0035:
                    continue
                pitch = estimate_pitch(mono_fr, sr / decim)
                if pitch:
                    pcs = next((sp for s0, s1, sp in sec_bounds if s0 <= probe < s1), default_pcs)
                    errors.append(_scale_cents_error(pitch, pcs))
                    centers.append(int(probe))
        if not centers:
            issues.append("主唱无有效基频")
        else:
            cents = round(float(np.median(errors)),1)
            if cents > 80:
                issues.append("稳定音偏离旋律")
            if stems and "vocal" in stems:
                # Measure the actual post-fader sum, excluding muted channels.
                half = max(1,round(.01*sr))
                idx = np.array(centers)[:,None]+np.arange(-half,half)
                idx = idx[idx[:,-1] < len(stems["vocal"])]
                def mono(x):
                    if x.ndim == 1:
                        return x[idx].astype(float)
                    return .5*(x[:,0][idx].astype(float)+x[:,1][idx])
                def band(x):
                    freq = fft.rfftfreq(half*2,1/sr)
                    y = fft.rfft(x*np.hanning(half*2),axis=1)
                    return float(np.sum(abs(y[:,(freq>=1000)&(freq<=3500)])**2))
                voice = mono(stems["vocal"])
                if blueprint.tracks_mix and "vocal" not in active:
                    voice.fill(0)
                backing = np.zeros_like(voice,dtype=float)
                for name,x in stems.items():
                    if name != "vocal" and (not blueprint.tracks_mix or name in active):
                        backing += mono(x)
                margin = round(10*math.log10((band(voice)+1e-10)/(band(backing)+1e-10)),1)
                if margin < -24 or not np.any(voice):
                    issues.append("主唱静音或被伴奏掩蔽")
    return cents, margin, issues


def evaluate_g5(blueprint, master, sr, dry_vocal=None, stems=None, vocal_analysis=None, *, engine_mode: str = "symbolic_whitebox"):
    from scipy import fft
    issues = []
    if master.ndim == 1:
        master = np.column_stack((master,master))
    # Check every boundary in either channel. Use short windows for HF energy.
    jump = 0.
    if len(master) > 1:
        # A legitimate snare transient has neighbouring attack energy.
        # A discontinuity in a quiet neighbourhood does not.
        for i in range(0,len(master),131072):
            diff = master[i+1:i+131073] - master[i:min(i+131072,len(master)-1)]
            np.abs(diff,out=diff)
            peak = diff.max(initial=0.)
            jump = max(peak,jump)
            if peak <= .5:
                continue
            pos, channel = np.unravel_index(diff.argmax(),diff.shape)
            vicinity = diff[max(0,pos-16):pos+17,channel]
            if diff[pos,channel] > 1.25 or diff[pos,channel] > 8*np.mean(vicinity):
                issues.append("拼接爆音")
                break
    width = 1024
    hf = 0.
    if len(master) >= width and sr >= 20000:
        blocks = master[:len(master)//width*width].reshape(-1,width,2)[::12]
        power = abs(fft.rfft(blocks*np.hanning(width)[None,:,None],axis=1))**2
        hf = float(power[:,int(8500*width/sr):].sum()/(power.sum()+1e-9))
        if hf > .45:
            issues.append("高频刺耳")
    cents, margin, voice_issues = (vocal_analysis.result() if vocal_analysis is not None else
        measure_vocal_clarity(blueprint, sr, dry_vocal, stems, engine_mode=engine_mode))
    issues.extend(voice_issues)
    info = f"音准 {cents if cents is not None else '—'} cent · 清晰度 {margin if margin is not None else '—'} dB"
    return dict(passed=not issues,score=0 if issues else 100, pitch_error_cents=cents,
                clarity_db=margin,peak_delta=round(float(jump),5),high_frequency_ratio=round(hf,5),
                summary=" · ".join(issues+[info]))


def run_audio_qa_gate(
    blueprint: WishBlueprint,
    audio_or_wav_path: str | Path | np.ndarray,
    sample_rate: int = 44100,
    *, dry_vocal=None, stems=None, check_stems=True, vocal_analysis=None, engine_mode: str = "",
) -> QAReport:
    """Executes all 5 deterministic hard gates (`G1`..`G5`) and returns a traceable `QAReport`."""
    stereo, sr = _load_audio_stereo(audio_or_wav_path, sample_rate=sample_rate)
    acoustic = None
    bp_hash = compute_blueprint_hash(blueprint)
    resolved_engine = engine_mode or "symbolic_whitebox"
    if isinstance(audio_or_wav_path, (str, Path)):
        folder = Path(audio_or_wav_path).parent
        if (folder / "render_manifest.json").is_file():
            try:
                from .safe_fs import safe_read_bytes
                manifest = json.loads(safe_read_bytes(folder, "render_manifest.json", max_bytes=2 << 20))
                if not engine_mode:
                    resolved_engine = str(manifest.get("engine_mode") or "symbolic_whitebox")
                if resolved_engine in ("ace_step_1_5","remote_gpu") and not manifest.get("stems_split") and not (folder / "dry/vocal.wav").is_file():
                    check_stems = False
            except Exception:
                pass

    if 262144 <= len(stereo) <= 6000000:
        # Run both complete gates on the same decoded PCM. Cap peak memory for long songs.
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="loudness") as pool:
            acoustic = pool.submit(evaluate_g5,blueprint,stereo,sr,dry_vocal,stems,vocal_analysis,engine_mode=resolved_engine) if stems or vocal_analysis else None
            loudness = pool.submit(evaluate_g2_loudness_dynamics, stereo, sr)
            g1 = evaluate_g1_true_peak(stereo, sr)
            g2 = loudness.result()
    else:
        g1 = evaluate_g1_true_peak(stereo, sr)
        g2 = evaluate_g2_loudness_dynamics(stereo, sr)
    g3 = evaluate_g3_harmonic_alignment(blueprint)
    g4 = evaluate_g4_prosody_and_lyrics(blueprint)

    if check_stems and isinstance(audio_or_wav_path,(str,Path)) and blueprint.vocal_gender != "instrumental":
        folder = Path(audio_or_wav_path).parent
        if (folder/"stems/vocal.wav").is_file():
            from .safe_fs import safe_read_bytes
            stems = {}
            for track in blueprint.tracks_mix:
                if not (folder/"stems"/(track.name+".wav")).is_file():
                    continue
                raw = safe_read_bytes(folder,"stems/"+track.name+".wav",max_bytes=240<<20)
                if canonical_pcm16_info(raw[:44]):
                    stems[track.name] = np.frombuffer(raw, dtype="<i2",offset=44).reshape(-1,2)
            if dry_vocal is None and (folder/"dry/vocal.wav").is_file():
                dry_vocal = folder/"dry/vocal.wav"
            if isinstance(dry_vocal,(str,Path)):
                dry_vocal = _load_audio_stereo(dry_vocal)[0]
            if dry_vocal is None:
                dry_vocal = stems.get("vocal")
    g5 = acoustic.result() if acoustic else evaluate_g5(blueprint,stereo,sr,dry_vocal,stems,vocal_analysis,engine_mode=resolved_engine)
    gates = {
        "G5_acoustic_clarity": g5,
        "G1_true_peak": g1,
        "G2_loudness_dynamics": g2,
        "G3_harmonic_alignment": g3,
        "G4_prosody_and_cliche": g4,
    }

    overall = round(
        0.25 * float(g1["score"])
        + 0.25 * float(g2["score"])
        + 0.25 * float(g3["score"])
        + 0.25 * float(g4["score"]),
        1,
    )
    overall = round(.8*overall+.2*g5["score"],1)
    passed = all(bool(g["passed"]) for g in gates.values())

    warnings: list[str] = []
    for g_key, g_val in gates.items():
        if not g_val["passed"]:
            warnings.append(f"[{g_key}] {g_val['summary']}")

    return QAReport(
        passed=passed,
        overall_score=overall,
        blueprint_hash=bp_hash,
        gates=gates,
        warnings=warnings,
    )


evaluate_all_gates = run_audio_qa_gate
