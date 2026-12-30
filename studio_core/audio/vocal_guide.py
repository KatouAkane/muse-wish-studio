"""Trilingual Singing Guide Synthesizer (`edge-tts` Router + Offline Formant Vocaloid Fallback).

Supports Chinese (`zh`), Japanese (`ja`), English (`en`), and bilingual (`zh_en`, `ja_en`):
1. Automatic `edge-tts` neural voice routing by language & vocal gender (with non-blocking timeout guard).
2. 100% offline multilingual vowel formant singing synthesizer (`F1/F2/F3` cascade/parallel resonators +
   consonant transient articulation + Japanese geminate `っ` staccato & moraic `ん` nasal murmur).
3. Exact MIDI pitch locking, legato portamento glide, and delayed natural vibrato (`~5.4 Hz`).
"""

from __future__ import annotations

import asyncio
import math
import re
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf
from scipy import signal

from ..models import LyricToken, WishBlueprint

try:
    import edge_tts as _edge_tts_mod
except Exception:  # pragma: no cover - optional online neural TTS package
    _edge_tts_mod = None


EDGE_TTS_VOICE_MAP: dict[tuple[str, str], str] = {
    ("zh", "female"): "zh-CN-XiaoxiaoNeural",
    ("zh", "male"): "zh-CN-YunxiNeural",
    ("ja", "female"): "ja-JP-NanamiNeural",
    ("ja", "male"): "ja-JP-KeitaNeural",
    ("en", "female"): "en-US-AriaNeural",
    ("en", "male"): "en-US-GuyNeural",
}

# Vowel formant center frequencies (F1, F2, F3 in Hz) calibrated for clear singing projection
VOWEL_FORMANTS_HZ: dict[str, tuple[float, float, float]] = {
    "a": (780.0, 1220.0, 2620.0),
    "e": (510.0, 1880.0, 2560.0),
    "i": (310.0, 2300.0, 2980.0),
    "o": (470.0, 890.0, 2520.0),
    "u": (340.0, 780.0, 2420.0),
    "n": (280.0, 1450.0, 2320.0),
}


def select_edge_tts_voice(
    language_mode: str = "zh",
    vocal_gender: str = "female",
    sample_text: str = "",
) -> str:
    """Selects the optimal neural voice ID across `zh`, `ja`, `en` and mixed bilingual lines."""
    gender = "male" if vocal_gender == "male" else "female"
    if sample_text:
        if re.search(r"[\u3040-\u30ff]", sample_text):
            return EDGE_TTS_VOICE_MAP[("ja", gender)]
        if re.search(r"[\u4e00-\u9fff]", sample_text):
            base = "ja" if language_mode.startswith("ja") else "zh"
            return EDGE_TTS_VOICE_MAP[(base, gender)]
        if re.search(r"[A-Za-z]", sample_text):
            return EDGE_TTS_VOICE_MAP[("en", gender)]

    primary_lang = language_mode.split("_")[0]
    if primary_lang not in ("zh", "ja", "en"):
        primary_lang = "zh"
    return EDGE_TTS_VOICE_MAP[(primary_lang, gender)]


def _extract_token_phonetics(tok: LyricToken) -> tuple[str, str, bool]:
    """Returns `(consonant_class, vowel_key, is_staccato_geminate)` from a `LyricToken`."""
    if tok.lang == "ja" and tok.text in ("っ", "ッ") or tok.phonetic == "q":
        return "none", "a", True
    if tok.lang == "ja" and tok.text in ("ん", "ン") or tok.phonetic == "n":
        return "nasal", "n", False

    import unicodedata
    reading = tok.phonetic or tok.text
    if re.search(r"[ぁ-ヿ]", reading):
        from ..prosody_guard import split_japanese_morae
        reading = "".join(m[1] for m in split_japanese_morae(reading))
    reading = unicodedata.normalize("NFD", reading.lower()).translate(
        str.maketrans("ɑæɒɛəɪʊɔʌʃθŋ", "aaoeeiuoastn"))
    ph = re.sub(r"[^a-z]", "", reading)
    if not ph:
        return "none", "a", False

    # Classify leading consonant articulation
    cons = "none"
    if ph.startswith(("sh", "ch", "ts", "s", "z", "f", "h", "x", "th")):
        cons = "fricative"
    elif ph.startswith(("p", "t", "k", "b", "d", "g", "q", "j", "c")):
        cons = "plosive"
    elif ph.startswith(("m", "n", "l", "r", "w", "y")):
        cons = "sonorant"

    # Priority vowel nucleus detection
    if ph.endswith(("ng", "n")) and not any(v in ph for v in "aeiou"):
        vowel = "n"
    elif "a" in ph:
        vowel = "a"
    elif "o" in ph:
        vowel = "o"
    elif "e" in ph:
        vowel = "e"
    elif "i" in ph or "y" in ph:
        vowel = "i"
    elif "u" in ph or "v" in ph:
        vowel = "u"
    else:
        vowel = "a"

    return cons, vowel, False


def _resonator_sos(freq_hz: float, bw_hz: float, sr: int) -> np.ndarray:
    f0 = float(np.clip(freq_hz, 80.0, 0.45 * sr))
    q = max(1.2, f0 / max(40.0, bw_hz))
    w0 = 2.0 * math.pi * f0 / sr
    c = math.cos(w0)
    alpha = math.sin(w0) / (2.0 * q)
    b0 = alpha
    b1 = 0.0
    b2 = -alpha
    a0 = 1.0 + alpha
    a1 = -2.0 * c
    a2 = 1.0 - alpha
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def synthesize_formant_note(
    tok: LyricToken,
    n_samples: int,
    sr: int,
    vocal_gender: str = "female",
    prev_midi_pitch: int | None = None,
    legato_from_prev: bool = False,
) -> np.ndarray:
    """Synthesizes a single sung `LyricToken` with vowel formants, MIDI pitch glide, and vibrato."""
    if n_samples <= 16:
        return np.zeros(max(0, n_samples), dtype=np.float64)

    from .vocal_articulation import color, contour
    from dataclasses import replace
    if tok.phonetic_override:
        if tok.lang=="ja":
            from ..prosody_guard import split_japanese_morae
            morae = split_japanese_morae(tok.phonetic_override)
            if len(morae)>1:
                weights = [1 if roman=="q" else 2 for _,roman,_ in morae]
                edges = np.rint(np.cumsum([0]+weights)*n_samples/sum(weights)).astype(int)
                return np.concatenate([
                    synthesize_formant_note(
                        replace(tok,text=kana,phonetic=roman,phonetic_override=""),
                        int(edges[i+1]-edges[i]),sr,vocal_gender,
                        prev_midi_pitch if not i else tok.midi_pitch,legato_from_prev or i>0)
                    for i,(kana,roman,_) in enumerate(morae)])
        tok = replace(tok, phonetic=tok.phonetic_override, text=tok.phonetic_override)
    cons_type, vowel_key, is_geminate = _extract_token_phonetics(tok)
    if is_geminate:
        # Japanese `っ` sokuon: crisp short attack then rhythmic glottal breath pause
        active = min(n_samples, max(8, int(n_samples * 0.32)))
        out = np.zeros(n_samples, dtype=np.float64)
        out[:active] = synthesize_formant_note(
            LyricToken(text="a", lang="ja", phonetic="a", midi_pitch=tok.midi_pitch, duration_beats=0.2),
            active,
            sr=sr,
            vocal_gender=vocal_gender,
        ) * 0.55
        return out

    t = np.arange(n_samples) / sr
    f0_t = contour(tok, t, n_samples/sr, prev_midi_pitch if legato_from_prev else None)
    phase = 2.0 * math.pi * np.cumsum(f0_t) / sr

    # Band-limited Rosenberg-inspired glottal harmonic pulse train
    max_f0 = float(np.max(f0_t))
    max_h = min(28, max(4, int((0.44 * sr) / max(60.0, max_f0))))
    glottal = np.zeros(n_samples, dtype=np.float64)
    for h in range(1, max_h + 1):
        glottal += (1.0 / (h ** 1.12)) * np.sin(h * phase)

    # Parallel 3-formant vocal tract filter
    formant_scale = 1.10 if vocal_gender != "male" else 0.93
    f1, f2, f3 = VOWEL_FORMANTS_HZ.get(vowel_key, VOWEL_FORMANTS_HZ["a"])
    y_f1 = signal.sosfilt(_resonator_sos(f1 * formant_scale, 95.0, sr), glottal) * 1.00
    y_f2 = signal.sosfilt(_resonator_sos(f2 * formant_scale, 130.0, sr), glottal) * 0.62
    y_f3 = signal.sosfilt(_resonator_sos(f3 * formant_scale, 180.0, sr), glottal) * 0.30
    voiced = (y_f1 + y_f2 + y_f3) + 0.18 * np.sin(phase)

    # Initial consonant articulation transient
    rng = np.random.default_rng(int(abs(tok.beat_start)*1000)+int(abs(tok.midi_pitch)))
    cons_samples = min(n_samples // 3, int(sr * 0.026))
    if cons_samples > 8 and cons_type in ("fricative", "plosive"):
        noise = rng.standard_normal(cons_samples)
        c_freq = 4200.0 if cons_type == "fricative" else 1900.0
        shaped = signal.sosfilt(_resonator_sos(c_freq, 900.0, sr), noise)
        c_env = np.linspace(1.0, 0.0, cons_samples, dtype=np.float64)
        voiced[:cons_samples] *= np.linspace(0.25, 1.0, cons_samples, dtype=np.float64)
        voiced[:cons_samples] += shaped * c_env * (0.24 if cons_type == "fricative" else 0.18)

    # Smooth breathy singing envelope
    att_n = min(n_samples // 3, max(8, int(sr * (0.018 if legato_from_prev else 0.026))))
    rel_n = min(max(8, n_samples - att_n), max(12, int(sr * 0.042)))
    sus_n = max(0, n_samples - att_n - rel_n)
    accent_boost = 1.08 if tok.tone_or_stress >= 2 else 0.96
    env = np.concatenate(
        [
            np.linspace(0.0, 1.0, att_n, endpoint=False, dtype=np.float64),
            np.linspace(1.0, 0.86, sus_n, endpoint=False, dtype=np.float64),
            np.linspace(0.86, 0.0, rel_n, endpoint=True, dtype=np.float64),
        ]
    )[:n_samples]

    peak = float(np.max(np.abs(voiced)) + 1e-9)
    return color((voiced / peak) * env * 0.44 * accent_boost, tok, sr)


async def _fetch_edge_tts_wav_async(text: str, voice: str, out_media_path: Path) -> bool:
    if _edge_tts_mod is None or not text.strip():
        return False
    comm = _edge_tts_mod.Communicate(text=text, voice=voice)
    await comm.save(str(out_media_path))
    return out_media_path.exists() and out_media_path.stat().st_size > 256


def try_synthesize_edge_tts_reference(
    text: str,
    language_mode: str = "zh",
    vocal_gender: str = "female",
    output_audio_path: str | Path | None = None,
    timeout_sec: float = 2.8,
) -> dict[str, Any]:
    """Attempts fast neural `edge-tts` speech generation; returns status without blocking offline runs."""
    voice = select_edge_tts_voice(language_mode=language_mode, vocal_gender=vocal_gender, sample_text=text)
    if _edge_tts_mod is None or not text.strip():
        return {"used_edge_tts": False, "voice": voice, "reason": "edge_tts unavailable or empty text"}

    target = Path(output_audio_path) if output_audio_path else Path(tempfile.gettempdir()) / "musewish_tts_probe.mp3"
    try:
        coro = asyncio.wait_for(_fetch_edge_tts_wav_async(text, voice, target), timeout=timeout_sec)
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if loop and loop.is_running():
            return {"used_edge_tts": False, "voice": voice, "reason": "event_loop_busy_using_formant_synth"}
        ok = asyncio.run(coro)
        return {"used_edge_tts": bool(ok), "voice": voice, "path": str(target) if ok else ""}
    except Exception as exc:
        return {"used_edge_tts": False, "voice": voice, "reason": f"offline_fallback:{type(exc).__name__}"}


def _modulate_tts_envelope_onto_singing(
    singing_mono: np.ndarray,
    tts_path: Path,
    sr: int,
) -> np.ndarray:
    """Blends neural TTS consonant/syllable amplitude envelope onto MIDI-pitched formant carrier."""
    try:
        tts_audio, tts_sr = sf.read(str(tts_path), always_2d=False)
        if tts_audio.ndim > 1:
            tts_audio = np.mean(tts_audio, axis=1)
        if len(tts_audio) < 64:
            return singing_mono
        resampled = signal.resample(tts_audio.astype(np.float64), len(singing_mono))
        win = max(16, int(sr * 0.015))
        env = np.convolve(np.abs(resampled), np.ones(win) / win, mode="same")
        env_norm = env / (np.max(env) + 1e-9)
        return singing_mono * (0.68 + 0.32 * env_norm)
    except Exception:
        return singing_mono


def synthesize_vocal_guide_stem(
    blueprint: WishBlueprint,
    total_samples: int,
    sample_rate: int = 44100,
    prefer_edge_tts: bool = False,
) -> np.ndarray:
    """Renders the stereo singing guide stem aligned to `LyricToken` beats, MIDI pitches, and vibrato."""
    sr = max(8000, int(sample_rate))
    stereo = np.zeros((total_samples, 2), dtype=np.float64)
    if blueprint.vocal_gender == "instrumental" or total_samples <= 0:
        return stereo

    bpm = max(48, int(blueprint.bpm))
    beats_per_bar = blueprint.beats_per_bar()
    sec_per_beat = 60.0 / bpm

    sec_beat_offset = 0.0
    for sec in blueprint.sections:
        sec_samples_start = int(round(sec_beat_offset * sec_per_beat * sr))
        sec_samples_end = min(total_samples, int(round((sec_beat_offset + sec.bars * beats_per_bar) * sec_per_beat * sr)))

        if sec.lyric_tokens and sec_samples_end > sec_samples_start:
            sec_mono = np.zeros(sec_samples_end - sec_samples_start, dtype=np.float64)
            prev_pitch: int | None = None
            prev_end_beat: float = -99.0

            for tok in sec.lyric_tokens:
                rel_start_s = float(tok.beat_start) * sec_per_beat
                dur_s = max(0.10, float(tok.duration_beats) * sec_per_beat)
                i0 = int(round(rel_start_s * sr))
                i1 = min(len(sec_mono), i0 + max(24, int(round(dur_s * sr))))
                if i0 < 0 or i0 >= len(sec_mono) or i1 <= i0:
                    continue

                is_legato = (float(tok.beat_start) - prev_end_beat) <= 0.16
                note_wave = synthesize_formant_note(
                    tok=tok,
                    n_samples=i1 - i0,
                    sr=sr,
                    vocal_gender=blueprint.vocal_gender,
                    prev_midi_pitch=prev_pitch,
                    legato_from_prev=is_legato,
                )
                if tok.breath_before:
                    from .vocal_articulation import breathe
                    breathe(sec_mono, i0, sr)
                sec_mono[i0:i1] += note_wave
                prev_pitch = int(tok.midi_pitch)
                prev_end_beat = float(tok.beat_start) + float(tok.duration_beats)

            if prefer_edge_tts and sec.lyrics_lines:
                from ..readings import singing_lines
                joined_text = " ".join(singing_lines(sec,blueprint.language_mode))
                with tempfile.TemporaryDirectory() as tmp_d:
                    tts_file = Path(tmp_d) / "sec_tts.wav"
                    tts_res = try_synthesize_edge_tts_reference(
                        text=joined_text,
                        language_mode=blueprint.language_mode,
                        vocal_gender=blueprint.vocal_gender,
                        output_audio_path=tts_file,
                        timeout_sec=2.5,
                    )
                    if tts_res.get("used_edge_tts"):
                        sec_mono = _modulate_tts_envelope_onto_singing(sec_mono, tts_file, sr)

            stereo[sec_samples_start:sec_samples_end] += sec_mono[:, None]

        sec_beat_offset += float(sec.bars * beats_per_bar)

    return stereo
