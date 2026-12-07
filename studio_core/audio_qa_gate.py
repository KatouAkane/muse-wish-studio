"""4-Gate Deterministic Audio, Harmony & Trilingual Prosody QA Gate (MIT Clean-Room).

Gates enforced with 0 LLM tokens:
- `G1` Anti-Clipping & True Peak Gate: 4x oversampled inter-sample True Peak (`<= -0.5 dBTP`),
  zero digital clipping runs, finite samples, and low DC offset.
- `G2` Loudness & Dynamic Range Gate: ITU-R BS.1770-4 K-weighted integrated loudness (`LUFS`)
  within healthy musical range `[-26.0, -7.5] LUFS` plus crest factor `>= 4.0 dB`.
- `G3` Strong-Beat Harmonic & Voice-Leading Gate: Melody/bass notes aligned to key scale +
  active bar chord tones (supporting jazz/City Pop secondary dominants) and smooth chord voice leading.
- `G4` Trilingual Prosody & De-AI Cliché Gate: Zero `P0` banned clichés across `zh`/`ja`/`en`
  and trilingual tone/Mora/stress prosody score `>= 80.0`.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf
from scipy import signal

from .audio.offline_synth import rbj_high_shelf_sos, rbj_highpass_sos
from .lyric_style_linter import lint_lyrics_lines
from .models import QAReport, WishBlueprint, compute_blueprint_hash
from .prosody_guard import NOTE_TO_PC, SCALE_SEMITONES, evaluate_and_align_section
from .wish_composer import parse_chord_symbol
from .safe_fs import safe_open_read_binary


def _load_audio_stereo(audio_or_path: str | Path | np.ndarray, sample_rate: int = 44100) -> tuple[np.ndarray, int]:
    if isinstance(audio_or_path, (str, Path)):
        path = Path(audio_or_path)
        with safe_open_read_binary(path.parent, path.name) as stream:
            arr, sr = sf.read(stream, always_2d=True)
        return arr.astype(np.float64), int(sr)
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
    if stereo.size == 0 or not np.all(np.isfinite(stereo)):
        return {
            "passed": False,
            "score": 0.0,
            "sample_peak_dbfs": 99.0,
            "true_peak_dbtp": 99.0,
            "clipped_samples": int(stereo.size),
            "dc_offset": 1.0,
            "summary": "Audio buffer is empty or contains non-finite NaN/Inf values.",
        }

    abs_s = np.abs(stereo)
    sample_peak = float(np.max(abs_s))
    sample_peak_db = 20.0 * math.log10(max(sample_peak, 1e-12))

    oversampled = signal.resample_poly(stereo, up=4, down=1, axis=0)
    true_peak = float(np.max(np.abs(oversampled)))
    true_peak_dbtp = 20.0 * math.log10(max(true_peak, 1e-12))

    clipped_samples = int(np.sum(abs_s >= 0.999))
    dc_offset = float(np.max(np.abs(np.mean(stereo, axis=0))))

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
    y = signal.sosfilt(k_sos, stereo, axis=0)

    block_len = int(round(0.400 * sr))
    hop_len = max(1, int(round(0.100 * sr)))
    n_total = y.shape[0]

    if n_total < block_len:
        mean_sq = float(np.sum(np.mean(y * y, axis=0)))
        return round(-0.691 + 10.0 * math.log10(max(mean_sq, 1e-12)), 2)

    block_powers: list[float] = []
    for start in range(0, n_total - block_len + 1, hop_len):
        seg = y[start : start + block_len]
        p = float(np.sum(np.mean(seg * seg, axis=0)))
        block_powers.append(p)

    powers = np.array(block_powers, dtype=np.float64)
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
    rms = float(math.sqrt(float(np.mean(stereo * stereo)) + 1e-16))
    peak = float(np.max(np.abs(stereo)) + 1e-16)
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
    beats_per_bar = int(blueprint.time_sig.split("/")[0]) if "/" in blueprint.time_sig else 4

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

    strong_beat_positions = (0.0, 2.0) if beats_per_bar >= 4 else (0.0,)

    for sec in blueprint.sections:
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
            allowed_pcs = scale_pcs | active_chord_pcs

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
                support_pcs = active_chord_pcs if active_chord_pcs else scale_pcs
                if pc in support_pcs:
                    bass_strong_ok += 1
                    bass_ok += 1
            else:
                bass_passing_total += 1
                # Weak-beat bass allows chord tones or diatonic passing tones
                if pc in (active_chord_pcs | scale_pcs):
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

    beats_per_bar = int(blueprint.time_sig.split("/")[0]) if "/" in blueprint.time_sig else 4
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
            beats_per_bar=beats_per_bar,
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


def run_audio_qa_gate(
    blueprint: WishBlueprint,
    audio_or_wav_path: str | Path | np.ndarray,
    sample_rate: int = 44100,
) -> QAReport:
    """Executes all 4 deterministic hard gates (`G1`..`G4`) and returns a traceable `QAReport`."""
    stereo, sr = _load_audio_stereo(audio_or_wav_path, sample_rate=sample_rate)
    bp_hash = compute_blueprint_hash(blueprint)

    g1 = evaluate_g1_true_peak(stereo, sr)
    g2 = evaluate_g2_loudness_dynamics(stereo, sr)
    g3 = evaluate_g3_harmonic_alignment(blueprint)
    g4 = evaluate_g4_prosody_and_lyrics(blueprint)

    gates = {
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
