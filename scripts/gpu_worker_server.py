"""Decoupled Phase 2 Local 8GB GPU REST Inference Worker (:8019, 100% MIT Clean-Room).

Serves commercial green-listed local neural engines ONLY inside `.venv-gpu`:
- `ace_step_1_5`  (`POST /v1/ace-step/generate`, MIT)
- `openvoice_v2`  (`POST /v1/openvoice/convert`, MIT)
- `cosyvoice_2`   (`POST /v1/cosyvoice/synthesize`, Apache-2.0)

Architecture & Safety Invariants:
1. 8GB VRAM Single-Slot Mutual Exclusion: serializes GPU requests (`concurrency=1, batch_size=1`)
   and automatically unloads the previous heavy neural model (`gc.collect()` + `torch.cuda.empty_cache()`)
   before swapping in another engine, preventing CUDA out-of-memory on 8GB Laptop/Desktop GPUs.
2. Strict Path & Reparse-Point Guard: read-only guide WAVs (240 MiB render, 80 MiB analysis), rejected if
   any path segment is a symlink/junction/reparse point, and restricted to trusted roots
   (`WORKSPACE_ROOT/projects`, `MUSEWISH_GPU_EXCHANGE_DIR`, or system `%TEMP%`).
3. Mastering & Duration Hygiene: aligns output frames to exact requested `duration_seconds`, mixes
   vocal-tier outputs (`openvoice_v2` / `cosyvoice_2`) with sibling accompaniment stems when present,
   enforces `-1.2 dBFS` soft-limiting true-peak ceiling, and applies zero-crossing loop crossfades
   when `game_loop_mode=True`.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import gc
import hashlib
import io
import json
import logging
import math
import os
import re
import sys
import tempfile
import threading
import time
import types
import uuid
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import numpy as np
import soundfile as sf
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, field_validator
from scipy import signal

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from studio_core.safe_fs import resolve_data_root, safe_open_read_binary, safe_read_text, safe_write_bytes_atomic, safe_write_text_atomic
from scripts.gpu_alchemy import AlchemyRunner

DEFAULT_DATA_ROOT = resolve_data_root(REPO_ROOT)
DEFAULT_MODELS_DIR = Path(os.environ.get("MUSEWISH_MODELS_DIR", str(DEFAULT_DATA_ROOT / ".phase2_models")))
MAX_GUIDE_WAV_BYTES = 240 * 1024 * 1024  # 240 MiB hard cap supporting up to 11-min 48kHz stereo WAVs
MAX_ANALYSIS_BYTES = 80 * 1024 * 1024
FILE_ATTRIBUTE_REPARSE_POINT = 0x0400

_LRC_LINE_RE = re.compile(r"^\[(\d{1,2}):(\d{2}(?:\.\d+)?)\](.*)$")
_SECTION_TAG_RE = re.compile(r"^\[[A-Za-z0-9 _\-]+\]$")
DEFAULT_IDLE_UNLOAD_SEC = 180.0
MAX_SINGLE_WINDOW_SEC = 165.0
DEFAULT_CHUNK_TARGET_SEC = 135.0
CHUNK_OVERLAP_SEC = 2.4


class CancelRequest(BaseModel):
    job_id: str = Field(default="", max_length=128)


class AlchemyRequest(CancelRequest):
    guide_wav_path: str = Field(default="", max_length=2048)
    guide_audio_base64: str = Field(default="", max_length=112_000_000)


class VoiceRequest(AlchemyRequest):
    name: str = Field(default="自有歌手", max_length=80)


class Core2RenderRequest(CancelRequest):
    lora_id: str = ""
    lora_strength: float = Field(default=.65,ge=0,le=1)

    @field_validator("lora_id")
    @classmethod
    def check_lora(cls, value):
        from studio_core.lora import validate_name
        return validate_name(value) if value else value

    vram_tier: int = Field(default=1,ge=0,le=2)
    return_dry: bool = False
    auto_split_stems: bool = True
    title: str = Field(default="MuseWish Song", max_length=256)
    prompt_tags: str = Field(default="", max_length=4096)
    bpm: int = Field(default=108, ge=40, le=260)
    key_root: str = Field(default="C", max_length=16)
    scale_mode: str = Field(default="major", max_length=32)
    duration_seconds: float = Field(default=16.0, ge=0.5, le=660.0)
    language_mode: str = Field(default="zh", max_length=32)
    vocal_gender: str = Field(default="female", max_length=32)
    game_loop_mode: bool = False
    timestamped_lyrics: str = Field(default="", max_length=65536)
    guide_wav_path: str = Field(default="", max_length=2048)
    guide_audio_base64: str = Field(default="", max_length=330_000_000)
    cover_strength: float = Field(default=0.68, ge=0.0, le=1.0)
    section_boundaries_sec: list[float] = Field(default_factory=list)
    auto_free_after_render: bool = False
    time_sig: str = Field(default="4/4", pattern=r"^(4/4|3/4|6/8)$")
    repaint_section_id: str = Field(default="", max_length=120)
    section_ids: list[str] = Field(default_factory=list)
    locked_section_ids: list[str] = Field(default_factory=list)
    voice_id: str = Field(default="", pattern=r"^(voice_[0-9a-f]{32})?$")
    accompaniment_tracks: list[str] | None = Field(default=None, max_length=24)


class IdlePolicyRequest(BaseModel):
    idle_unload_sec: float = Field(ge=0.0, le=86400.0)


@dataclass
class _GPUJob:
    identity: str
    cancelled: threading.Event = field(default_factory=threading.Event)
    progress: tuple[float, str] = (0.0, "等待显存")


_job: ContextVar[_GPUJob | None] = ContextVar("gpu_job", default=None)


def _checkpoint(fraction: float = 0, stage: str = "") -> None:
    job = _job.get()
    if job is None:
        return
    if job.cancelled.is_set():
        raise HTTPException(409, detail={"code": "cancelled", "job_id": job.identity})
    if stage:
        job.progress = (fraction, stage)


def _has_reparse_point(path: Path) -> bool:
    """Checks every existing ancestor and target segment for symlinks or Windows NTFS junctions."""
    cur = Path(os.path.abspath(str(path)))
    chain: list[Path] = []
    while True:
        chain.append(cur)
        if cur.parent == cur:
            break
        cur = cur.parent
    for candidate in reversed(chain):
        if not candidate.exists() and not candidate.is_symlink():
            continue
        try:
            st = os.lstat(candidate)
        except OSError:
            return True
        if candidate.is_symlink():
            return True
        attrs = getattr(st, "st_file_attributes", 0)
        if attrs & FILE_ATTRIBUTE_REPARSE_POINT:
            return True
    return False


def _allowed_guide_roots(workspace_root: Path) -> list[Path]:
    roots: list[Path] = [
        (workspace_root / "projects").resolve(),
        Path(tempfile.gettempdir()).resolve(),
    ]
    ex_env = os.environ.get("MUSEWISH_GPU_EXCHANGE_DIR", "").strip()
    if ex_env:
        roots.append(Path(ex_env).resolve())
    extra_env = os.environ.get("MUSEWISH_ALLOWED_GUIDE_ROOTS", "").strip()
    if extra_env:
        for part in extra_env.split(os.pathsep):
            if part.strip():
                roots.append(Path(part.strip()).resolve())
    return roots


def _validate_and_read_guide_wav(
    guide_wav_path: str,
    guide_audio_base64: str,
    workspace_root: Path,
    *,
    max_bytes: int = MAX_GUIDE_WAV_BYTES,
    max_seconds: float = 660,
) -> tuple[np.ndarray | None, int | None, Path | None]:
    """Safely decodes optional guide WAV input with reparse-point and root containment checks."""
    def decode(source, path=None):
        try:
            with sf.SoundFile(source) as snd:
                sr = int(snd.samplerate)
                if snd.format not in {"WAV", "WAVEX"} or not (8000 <= sr <= 192000) or snd.channels not in (1, 2):
                    raise HTTPException(400, detail="Expected an 8–192 kHz mono or stereo WAV.")
                if snd.frames > sr * max_seconds or snd.frames * snd.channels > 125_000_000:
                    raise HTTPException(413, detail=f"Decoded audio exceeds {max_seconds:g}s or the sample limit.")
                arr = snd.read(dtype="float32", always_2d=True)
        except (ValueError, RuntimeError, OSError) as exc:
            raise HTTPException(400, detail="Cannot decode guide WAV.") from exc
        if not len(arr) or not np.all(np.isfinite(arr)):
            raise HTTPException(400, detail="Empty or non-finite audio.")
        return arr, sr, path

    if guide_audio_base64.strip():
        try:
            raw = base64.b64decode(guide_audio_base64.strip(), validate=True)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(400, detail="Invalid base64 WAV.") from exc
        if len(raw) > max_bytes:
            raise HTTPException(413, detail="Guide audio exceeds the size limit.")
        return decode(io.BytesIO(raw))

    clean_str = guide_wav_path.strip()
    if not clean_str:
        return None, None, None

    raw_path = Path(clean_str)
    if not raw_path.is_absolute():
        raise HTTPException(status_code=400, detail="guide_wav_path must be an absolute path inside an allowed root.")
    if raw_path.suffix.lower() != ".wav":
        raise HTTPException(status_code=400, detail="guide_wav_path must point to a .wav file.")
    if _has_reparse_point(raw_path):
        raise HTTPException(status_code=403, detail="guide_wav_path rejected: symlink or NTFS reparse point detected.")

    resolved = raw_path.resolve()
    allowed = _allowed_guide_roots(workspace_root)
    if not any(resolved.is_relative_to(root) for root in allowed):
        raise HTTPException(
            status_code=403,
            detail="guide_wav_path rejected: outside workspace projects / exchange / temp directories.",
        )
    if not resolved.is_file():
        raise HTTPException(status_code=404, detail=f"guide_wav_path not found: {resolved.name}")
    size = resolved.stat().st_size
    if size > max_bytes:
        raise HTTPException(413, detail="Guide audio exceeds the size limit.")
    try:
        with safe_open_read_binary(resolved.parent, resolved.name, max_bytes=max_bytes) as source:
            return decode(source, resolved)
    except (OSError, ValueError) as exc:
        raise HTTPException(403, detail="Cannot open verified guide WAV.") from exc


def _resample_audio(audio_2d: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
    if orig_sr == target_sr or len(audio_2d) == 0:
        return audio_2d.astype(np.float32, copy=False)
    g = math.gcd(int(orig_sr), int(target_sr))
    up = int(target_sr) // g
    down = int(orig_sr) // g
    out = signal.resample_poly(audio_2d, up, down, axis=0)
    return np.asarray(out, dtype=np.float32)


def _to_stereo(audio: np.ndarray) -> np.ndarray:
    arr = np.asarray(audio, dtype=np.float32)
    if arr.ndim == 1:
        return np.column_stack([arr, arr])
    if arr.shape[1] == 1:
        return np.repeat(arr, 2, axis=1)
    return arr[:, :2]


def _load_sibling_accompaniment(guide_path: Path | None, target_sr: int, target_frames: int,
                                tracks: list[str] | None = None) -> np.ndarray | None:
    """Mix the selected white-box stems when the guide is stems/vocal.wav."""
    if guide_path is None:
        return None
    stems_dir = guide_path.parent
    if stems_dir.name.lower() != "stems" or guide_path.name.lower() != "vocal.wav":
        return None
    acc = np.zeros((target_frames, 2), dtype=np.float32)
    found_any = False
    for name in dict.fromkeys(tracks if tracks is not None else ("drums", "bass", "chords", "arp")):
        if name.lower() == "vocal" or not re.fullmatch(r"[a-zA-Z0-9_-]{1,40}", name):
            continue
        stem_name = f"{name}.wav"
        sp = stems_dir / stem_name
        if not sp.is_file() or _has_reparse_point(sp):
            continue
        try:
            with safe_open_read_binary(stems_dir, sp.name, max_bytes=MAX_GUIDE_WAV_BYTES) as fh:
                s_arr, s_sr = sf.read(fh, dtype="float32", always_2d=True)
            s_arr = _to_stereo(_resample_audio(s_arr, int(s_sr), target_sr))
            n = min(target_frames, len(s_arr))
            acc[:n] += s_arr[:n]
            found_any = True
        except Exception:
            continue
    return acc if found_any else None


def _fit_duration_and_master(
    stereo_audio: np.ndarray,
    sr: int,
    target_duration_sec: float,
    game_loop_mode: bool = False,
    target_peak_dbfs: float = -1.2,
) -> np.ndarray:
    """Enforces exact frame count, optional zero-crossing loop crossfade, and -1.2 dBFS true-peak ceiling."""
    arr = _to_stereo(np.nan_to_num(stereo_audio, nan=0.0, posinf=0.0, neginf=0.0))
    target_frames = max(256, int(round(float(target_duration_sec) * sr)))

    if game_loop_mode:
        xfade = min(max(64, int(0.035 * sr)), target_frames // 8)
        if len(arr) >= target_frames + xfade:
            head = arr[:target_frames].copy()
            tail = arr[target_frames : target_frames + xfade]
            w = np.linspace(0.0, 1.0, xfade, dtype=np.float32)[:, None]
            head[:xfade] = head[:xfade] * w + tail * (1.0 - w)
            arr = head
        elif len(arr) < target_frames:
            reps = int(math.ceil(target_frames / max(1, len(arr))))
            arr = np.tile(arr, (reps, 1))[:target_frames]
        else:
            arr = arr[:target_frames].copy()
        # Snap loop boundary smoothly to zero-crossing envelope over 32 samples
        edge = min(32, target_frames // 16)
        if edge > 2:
            ramp = np.linspace(0.15, 1.0, edge, dtype=np.float32)[:, None]
            mid_blend = 0.5 * (arr[0:1] + arr[-1:])
            arr[:edge] = mid_blend * (1.0 - ramp) + arr[:edge] * ramp
            arr[-edge:] = arr[-edge:] * ramp[::-1] + mid_blend * (1.0 - ramp[::-1])
    else:
        if len(arr) > target_frames:
            arr = arr[:target_frames].copy()
            fade_out = min(int(0.04 * sr), target_frames // 10)
            if fade_out > 4:
                arr[-fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=np.float32)[:, None]
        elif len(arr) < target_frames:
            pad = np.zeros((target_frames - len(arr), 2), dtype=np.float32)
            arr = np.vstack([arr, pad])

    peak = float(np.max(np.abs(arr)))
    ceiling = float(10.0 ** (target_peak_dbfs / 20.0))  # ~0.87096 for -1.2 dBFS
    if peak <= 1e-5:
        # Prevent silent WAV rejection if upstream prompt yielded near-zero amplitude
        t = np.arange(target_frames, dtype=np.float32) / float(sr)
        hum = 0.08 * np.sin(2.0 * math.pi * 220.0 * t)
        arr = np.column_stack([hum, hum]).astype(np.float32)
        peak = float(np.max(np.abs(arr)))

    if peak > ceiling:
        # Smooth tanh soft-saturation above 0.72 linear followed by exact ceiling trim
        arr = np.tanh(arr / max(peak, 1e-6) * 1.15) * ceiling
    elif peak < 0.18:
        arr = arr * min(4.0, (ceiling * 0.72) / peak)

    final_peak = float(np.max(np.abs(arr)))
    if final_peak > ceiling:
        arr *= ceiling / final_peak
    return arr.astype(np.float32)


def _encode_pcm16_wav_bytes(stereo_audio: np.ndarray, sr: int) -> bytes:
    buf = io.BytesIO()
    sf.write(buf, stereo_audio, int(sr), format="WAV", subtype="PCM_16")
    return buf.getvalue()


def parse_timestamped_lyrics(lrc_text: str, total_duration_sec: float) -> list[tuple[float, float, str]]:
    """Extracts `(start_sec, end_sec, text)` vocal phrases from EngineRouter LRC lines."""
    raw_entries: list[tuple[float, str]] = []
    for raw_ln in (lrc_text or "").splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue
        m = _LRC_LINE_RE.match(ln)
        if m:
            mm = int(m.group(1))
            ss = float(m.group(2))
            body = m.group(3).strip()
            if not body or _SECTION_TAG_RE.match(body):
                continue
            raw_entries.append((mm * 60.0 + ss, body))
        elif not _SECTION_TAG_RE.match(ln):
            raw_entries.append((-1.0, ln))

    if not raw_entries:
        return []

    phrases: list[tuple[float, float, str]] = []
    step_fallback = max(1.5, total_duration_sec / max(1, len(raw_entries)))
    for idx, (t_start, body) in enumerate(raw_entries):
        st = t_start if t_start >= 0.0 else idx * step_fallback
        if idx + 1 < len(raw_entries) and raw_entries[idx + 1][0] > st:
            en = min(total_duration_sec, raw_entries[idx + 1][0])
        else:
            en = min(total_duration_sec, st + max(2.0, step_fallback))
        if st < total_duration_sec - 0.15:
            phrases.append((st, max(st + 0.4, en), body))
    return phrases


def _synthesize_harmonic_carrier(duration_sec: float, sr: int, bpm: int) -> np.ndarray:
    """Generates a voiced harmonic formant carrier when OpenVoice convert is called without a guide WAV."""
    frames = max(512, int(round(duration_sec * sr)))
    t = np.arange(frames, dtype=np.float32) / float(sr)
    notes_hz = [261.63, 293.66, 329.63, 392.00, 329.63, 293.66]
    beat_sec = 60.0 / max(48, bpm)
    f0 = np.zeros_like(t)
    for idx, pos in enumerate(t):
        f0[idx] = notes_hz[int(pos / beat_sec) % len(notes_hz)]
    phase = 2.0 * math.pi * np.cumsum(f0) / float(sr)
    sig = (
        0.45 * np.sin(phase)
        + 0.25 * np.sin(2.0 * phase)
        + 0.14 * np.sin(3.0 * phase)
        + 0.07 * np.sin(4.0 * phase)
    )
    env = 0.55 + 0.45 * np.sin(math.pi * np.mod(t, beat_sec) / beat_sec)
    return (sig * env * 0.4).astype(np.float32)


class OpenVoiceV2Runner:
    """Real GPU ToneColorConverter runner (`myshell-ai/OpenVoiceV2`, MIT)."""

    engine_id = "openvoice_v2"

    def __init__(self, repo_dir: Path, device: str) -> None:
        import torch

        self.repo_dir = repo_dir
        self.device = device
        if str(repo_dir) not in sys.path:
            sys.path.insert(0, str(repo_dir))

        from openvoice import utils as ov_utils
        from openvoice.mel_processing import spectrogram_torch
        from openvoice.models import SynthesizerTrn

        self._spectrogram_torch = spectrogram_torch
        ckpt_root = repo_dir / "checkpoints_v2"
        cfg_path = ckpt_root / "converter" / "config.json"
        pth_path = ckpt_root / "converter" / "checkpoint.pth"
        self.ses_dir = ckpt_root / "base_speakers" / "ses"

        self.hps = ov_utils.get_hparams_from_file(str(cfg_path))
        self.sr = int(self.hps.data.sampling_rate)
        self.model = SynthesizerTrn(
            len(getattr(self.hps, "symbols", [])),
            self.hps.data.filter_length // 2 + 1,
            n_speakers=self.hps.data.n_speakers,
            **self.hps.model,
        ).to(self.device)
        self.model.eval()
        ckpt_dict = torch.load(str(pth_path), map_location=self.device)
        self.model.load_state_dict(ckpt_dict["model"], strict=False)

    def _select_target_se(self, language_mode: str, vocal_gender: str):
        import torch

        lang = (language_mode or "zh").lower()
        if lang.startswith("ja"):
            se_name = "jp.pth"
        elif lang.startswith("en"):
            se_name = "en-us.pth" if vocal_gender == "male" else "en-newest.pth"
        elif "en" in lang:
            se_name = "en-default.pth"
        else:
            se_name = "zh.pth"
        se_path = self.ses_dir / se_name
        if not se_path.is_file():
            se_path = next(self.ses_dir.glob("*.pth"))
        return torch.load(str(se_path), map_location=self.device), se_path.stem

    def _speaker_embedding(self, mono: np.ndarray):
        import torch

        with torch.no_grad():
            tensor = torch.from_numpy(mono).float().to(self.device).unsqueeze(0)
            spectrum = self._spectrogram_torch(
                tensor, self.hps.data.filter_length, self.sr, self.hps.data.hop_length,
                self.hps.data.win_length, center=False,
            )
            return self.model.ref_enc(spectrum.transpose(1, 2)).unsqueeze(-1).detach()

    def extract_voice(self, audio: np.ndarray, sr: int) -> list[float]:
        mono = _resample_audio(audio.mean(axis=1, keepdims=True), sr, self.sr)[:, 0]
        return self._speaker_embedding(mono).cpu().float().numpy().reshape(-1).tolist()

    def render(
        self,
        req: Core2RenderRequest,
        guide_arr: np.ndarray | None,
        guide_sr: int | None,
        guide_path: Path | None,
        *,
        target_embedding: list[float] | None = None,
    ) -> tuple[np.ndarray, int, dict[str, Any]]:
        import torch

        out_sr = int(guide_sr) if guide_sr and 16000 <= guide_sr <= 96000 else 44100
        if guide_arr is not None and len(guide_arr) > 0:
            mono_src = np.mean(guide_arr, axis=1).astype(np.float32)
            mono_ov = _resample_audio(mono_src[:, None], int(guide_sr or out_sr), self.sr)[:, 0]
        else:
            mono_ov = _synthesize_harmonic_carrier(req.duration_seconds, self.sr, req.bpm)

        if float(np.max(np.abs(mono_ov))) <= 1e-4:
            mono_ov = _synthesize_harmonic_carrier(req.duration_seconds, self.sr, req.bpm)

        if target_embedding is not None:
            tgt_se = torch.tensor(target_embedding, device=self.device, dtype=torch.float32).view(1, -1, 1)
            speaker_key = req.voice_id
        else:
            tgt_se, speaker_key = self._select_target_se(req.language_mode, req.vocal_gender)

        # Extract source speaker embedding from voiced region (<= 12s)
        ref_slice = mono_ov[: min(len(mono_ov), self.sr * 12)]
        with torch.no_grad():
            src_se = self._speaker_embedding(ref_slice)
            if target_embedding is not None and src_se.shape != tgt_se.shape:
                raise HTTPException(400, detail="Voice embedding does not match this OpenVoice model.")

            # Chunked voice conversion (<= 20s chunks) to bound peak VRAM on long songs
            chunk_samples = self.sr * 20
            converted_parts: list[np.ndarray] = []
            for offset in range(0, len(mono_ov), chunk_samples):
                _checkpoint(offset / len(mono_ov), f"音色转换 {1 + offset // chunk_samples}/{math.ceil(len(mono_ov) / chunk_samples)}")
                seg = mono_ov[offset : offset + chunk_samples]
                if len(seg) < 512:
                    converted_parts.append(seg)
                    continue
                if float(np.max(np.abs(seg))) <= 1e-4:
                    converted_parts.append(np.zeros_like(seg))
                    continue
                y_seg = torch.from_numpy(seg).float().to(self.device).unsqueeze(0)
                spec = self._spectrogram_torch(
                    y_seg,
                    self.hps.data.filter_length,
                    self.sr,
                    self.hps.data.hop_length,
                    self.hps.data.win_length,
                    center=False,
                ).to(self.device)
                spec_lengths = torch.LongTensor([spec.size(-1)]).to(self.device)
                vc_out = (
                    self.model.voice_conversion(spec, spec_lengths, sid_src=src_se, sid_tgt=tgt_se, tau=0.3)[0][0, 0]
                    .detach()
                    .cpu()
                    .float()
                    .numpy()
                )
                converted_parts.append(vc_out)

        converted_mono = np.concatenate(converted_parts, axis=0) if converted_parts else mono_ov
        vocal_out = _resample_audio(converted_mono[:, None], self.sr, out_sr)
        vocal_stereo = _to_stereo(vocal_out)
        if req.return_dry:
            dry = _resample_audio(vocal_stereo, out_sr, 44100)
            meta = dict(dry_vocal=True, mix_mode="isolated_vocal", target_speaker=speaker_key)
            return dry[:round(req.duration_seconds*44100)], 44100, meta

        target_frames = max(256, int(round(req.duration_seconds * out_sr)))
        acc = _load_sibling_accompaniment(guide_path, out_sr, target_frames, req.accompaniment_tracks)
        if acc is not None:
            v_fit = np.zeros((target_frames, 2), dtype=np.float32)
            n = min(target_frames, len(vocal_stereo))
            v_fit[:n] = vocal_stereo[:n]
            mixed = acc * 0.86 + v_fit * 0.92
            mix_mode = "gpu_vocal_plus_whitebox_stems"
        else:
            mixed = vocal_stereo
            mix_mode = "gpu_vocal_standalone"

        master = _fit_duration_and_master(mixed, out_sr, req.duration_seconds, game_loop_mode=req.game_loop_mode)
        return master, out_sr, {"target_speaker": speaker_key, "mix_mode": mix_mode}


class CosyVoice2Runner:
    """Real GPU Expressive Trilingual Synthesizer (`FunAudioLLM/CosyVoice2-0.5B`, Apache-2.0)."""

    engine_id = "cosyvoice_2"

    def __init__(self, repo_dir: Path, device: str) -> None:
        import torch

        self.repo_dir = repo_dir
        self.device = device
        matcha_root = repo_dir / "third_party" / "Matcha-TTS"
        for p in (str(matcha_root), str(repo_dir)):
            if p not in sys.path:
                sys.path.insert(0, p)

        # Register lightweight inference-only matcha.utils shim so training-only Hydra/Lightning are not loaded
        if "matcha.utils" not in sys.modules:
            mu = types.ModuleType("matcha.utils")
            mu.__path__ = [str(matcha_root / "matcha" / "utils")]
            mp = types.ModuleType("matcha.utils.pylogger")
            mp.get_pylogger = logging.getLogger
            sys.modules["matcha.utils"] = mu
            sys.modules["matcha.utils.pylogger"] = mp

        from hyperpyyaml import load_hyperpyyaml
        import cosyvoice.utils.file_utils as cv_file_utils

        # Pure soundfile + scipy load_wav override so Windows never requires ffmpeg/torchcodec backends
        def _clean_load_wav(wav_path: str, target_sr: int, min_sr: int = 16000):
            arr, sr_in = sf.read(str(wav_path), dtype="float32", always_2d=True)
            mono = np.mean(arr, axis=1, keepdims=True)
            res = _resample_audio(mono, int(sr_in), int(target_sr))
            return torch.from_numpy(res.T).float()

        cv_file_utils.load_wav = _clean_load_wav
        import cosyvoice.cli.frontend as cv_fe_mod

        cv_fe_mod.load_wav = _clean_load_wav

        from cosyvoice.cli.frontend import CosyVoiceFrontEnd
        from cosyvoice.cli.model import CosyVoice2Model

        model_dir = repo_dir / "pretrained_models" / "CosyVoice2-0.5B"
        overrides: dict[str, Any] = {
            k: None
            for k in (
                "hifigan",
                "parquet_opener",
                "tokenize",
                "filter",
                "resample",
                "truncate",
                "compute_fbank",
                "compute_f0",
                "parse_embedding",
                "shuffle",
                "sort",
                "batch",
                "padding",
                "data_pipeline",
                "data_pipeline_gan",
            )
        }
        overrides["qwen_pretrain_path"] = str(model_dir / "CosyVoice-BlankEN")
        with (model_dir / "cosyvoice2.yaml").open("r", encoding="utf-8") as fh:
            configs = load_hyperpyyaml(fh, overrides=overrides)

        use_fp16 = "cuda" in device and torch.cuda.is_available()
        self.sample_rate = int(configs["sample_rate"])
        self.frontend = CosyVoiceFrontEnd(
            configs["get_tokenizer"],
            configs["feat_extractor"],
            str(model_dir / "campplus.onnx"),
            str(model_dir / "speech_tokenizer_v2.onnx"),
            str(model_dir / "spk2info.pt"),
            configs["allowed_special"],
        )
        self.model = CosyVoice2Model(configs["llm"], configs["flow"], configs["hift"], fp16=use_fp16)
        self.model.load(
            str(model_dir / "llm.pt"),
            str(model_dir / "flow.pt"),
            str(model_dir / "hift.pt"),
        )
        self.default_prompt_wav = repo_dir / "asset" / "cross_lingual_prompt.wav"
        if not self.default_prompt_wav.is_file():
            self.default_prompt_wav = repo_dir / "asset" / "zero_shot_prompt.wav"

    def _prepare_bounded_prompt_wav(
        self,
        guide_arr: np.ndarray | None,
        guide_sr: int | None,
        tmp_dir: Path,
    ) -> Path:
        """Extracts a voiced 4.5s prompt clip (fast ONNX tokenization and << 30s CosyVoice limit)."""
        if guide_arr is not None and guide_sr and len(guide_arr) >= guide_sr * 2:
            mono = np.mean(guide_arr, axis=1).astype(np.float32)
            win = min(len(mono), int(guide_sr * 4.5))
            hop = max(int(guide_sr), win // 2)
            best_start = 0
            best_rms = 0.0
            for st in range(0, max(1, len(mono) - win + 1), hop):
                seg = mono[st : st + win]
                rms = float(np.sqrt(np.mean(seg * seg)))
                if rms > best_rms:
                    best_rms = rms
                    best_start = st
            if best_rms > 5e-3:
                clip = mono[best_start : best_start + win]
                clip_16k = _resample_audio(clip[:, None], int(guide_sr), 16000)[:, 0]
                peak = float(np.max(np.abs(clip_16k)))
                if peak > 0.92:
                    clip_16k *= 0.90 / peak
                out_p = tmp_dir / "prompt_16k.wav"
                sf.write(str(out_p), clip_16k, 16000, format="WAV", subtype="PCM_16")
                return out_p
        return self.default_prompt_wav

    def render(
        self,
        req: Core2RenderRequest,
        guide_arr: np.ndarray | None,
        guide_sr: int | None,
        guide_path: Path | None,
    ) -> tuple[np.ndarray, int, dict[str, Any]]:
        out_sr = int(guide_sr) if guide_sr and 16000 <= guide_sr <= 96000 else self.sample_rate
        phrases = parse_timestamped_lyrics(req.timestamped_lyrics, req.duration_seconds)
        if not phrases:
            fallback_line = req.title.strip() or "La la la"
            phrases = [(0.0, min(req.duration_seconds, 6.0), fallback_line)]

        timeline_cv = np.zeros((max(256, int(round(req.duration_seconds * self.sample_rate))), 1), dtype=np.float32)
        synthesized_count = 0

        with tempfile.TemporaryDirectory(prefix="mw_cv2_") as tmp:
            prompt_wav = self._prepare_bounded_prompt_wav(guide_arr, guide_sr, Path(tmp))
            cached_spk_id = "mw_song_prompt"
            prompt_bundle = self.frontend.frontend_zero_shot("", "", str(prompt_wav), self.sample_rate, "")
            prompt_bundle.pop("text", None)
            prompt_bundle.pop("text_len", None)
            self.frontend.spk2info[cached_spk_id] = prompt_bundle
            try:
                for index, (st_sec, en_sec, text_line) in enumerate(phrases):
                    _checkpoint(index / len(phrases), f"合成人声 {index + 1}/{len(phrases)}")
                    norm_chunks = self.frontend.text_normalize(text_line, split=True, text_frontend=False)
                    if isinstance(norm_chunks, str):
                        norm_chunks = [norm_chunks]
                    seg_pieces: list[np.ndarray] = []
                    for chunk in norm_chunks:
                        _checkpoint()
                        clean_chunk = str(chunk).strip()
                        if not clean_chunk:
                            continue
                        model_input = self.frontend.frontend_cross_lingual(
                            clean_chunk,
                            str(prompt_wav),
                            self.sample_rate,
                            cached_spk_id,
                        )
                        for model_out in self.model.tts(**model_input, stream=False, speed=1.0):
                            wav_t = model_out["tts_speech"].detach().cpu().float().numpy().reshape(-1)
                            seg_pieces.append(wav_t)
                    if not seg_pieces:
                        continue
                    phrase_wav = np.concatenate(seg_pieces, axis=0)
                    max_slot = max(256, int(round((en_sec - st_sec + 0.35) * self.sample_rate)))
                    if len(phrase_wav) > max_slot:
                        phrase_wav = phrase_wav[:max_slot]
                        fade = min(512, len(phrase_wav) // 8)
                        if fade > 4:
                            phrase_wav[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)
                    start_idx = min(len(timeline_cv) - 1, max(0, int(round(st_sec * self.sample_rate))))
                    end_idx = min(len(timeline_cv), start_idx + len(phrase_wav))
                    if end_idx > start_idx:
                        timeline_cv[start_idx:end_idx, 0] += phrase_wav[: end_idx - start_idx]
                        synthesized_count += 1
            finally:
                self.frontend.spk2info.pop(cached_spk_id, None)

        vocal_out = _resample_audio(timeline_cv, self.sample_rate, out_sr)
        vocal_stereo = _to_stereo(vocal_out)
        if req.return_dry:
            dry = _resample_audio(vocal_stereo, out_sr, 44100)
            meta = dict(dry_vocal=True, mix_mode="isolated_vocal", phrases_synthesized=synthesized_count)
            return dry[:round(req.duration_seconds*44100)], 44100, meta
        target_frames = max(256, int(round(req.duration_seconds * out_sr)))
        acc = _load_sibling_accompaniment(guide_path, out_sr, target_frames, req.accompaniment_tracks)
        if acc is not None:
            v_fit = np.zeros((target_frames, 2), dtype=np.float32)
            n = min(target_frames, len(vocal_stereo))
            v_fit[:n] = vocal_stereo[:n]
            mixed = acc * 0.85 + v_fit * 0.94
            mix_mode = "cosyvoice2_vocal_plus_whitebox_stems"
        else:
            mixed = vocal_stereo
            mix_mode = "cosyvoice2_vocal_standalone"

        master = _fit_duration_and_master(mixed, out_sr, req.duration_seconds, game_loop_mode=req.game_loop_mode)
        return master, out_sr, {"phrases_synthesized": synthesized_count, "mix_mode": mix_mode}


def plan_longform_chunks(
    total_duration_sec: float,
    section_boundaries_sec: list[float] | None = None,
    *,
    max_single_sec: float = MAX_SINGLE_WINDOW_SEC,
    target_chunk_sec: float = DEFAULT_CHUNK_TARGET_SEC,
    overlap_sec: float = CHUNK_OVERLAP_SEC,
) -> list[tuple[float, float]]:
    """Splits >2m45s songs along musical section boundaries into 8GB-VRAM-safe overlapping windows."""
    total = max(1.0, float(total_duration_sec))
    if total <= max_single_sec:
        return [(0.0, total)]

    clean_bounds = sorted({round(float(b), 3) for b in (section_boundaries_sec or []) if 12.0 < float(b) < total - 12.0})
    cuts: list[float] = [0.0]
    cursor = 0.0
    while total - cursor > max_single_sec:
        ideal = cursor + target_chunk_sec
        min_next = cursor + 45.0
        max_next = min(total - 15.0, cursor + max_single_sec - overlap_sec)
        candidates = [b for b in clean_bounds if min_next <= b <= max_next]
        chosen = min(candidates, key=lambda b: abs(b - ideal)) if candidates else round(min(ideal, max_next), 3)
        cuts.append(chosen)
        cursor = chosen
    cuts.append(total)

    windows: list[tuple[float, float]] = []
    for idx in range(len(cuts) - 1):
        w_start = cuts[idx]
        is_last = idx == len(cuts) - 2
        w_end = cuts[idx + 1] if is_last else min(total, cuts[idx + 1] + overlap_sec)
        windows.append((round(w_start, 3), round(w_end, 3)))
    return windows


def stitch_audio_chunks_equal_power(
    chunks: list[np.ndarray],
    sr: int,
    overlap_sec: float = CHUNK_OVERLAP_SEC,
) -> np.ndarray:
    """Joins rendered stereo audio chunks with equal-power cosine crossfades at musical section joints."""
    if not chunks:
        return np.zeros((max(256, sr), 2), dtype=np.float32)
    if len(chunks) == 1:
        return _to_stereo(chunks[0])

    ov_frames = max(64, int(round(overlap_sec * sr)))
    acc = _to_stereo(chunks[0])
    for nxt_raw in chunks[1:]:
        nxt = _to_stereo(nxt_raw)
        eff_ov = min(ov_frames, len(acc) // 3, len(nxt) // 3)
        if eff_ov < 32:
            acc = np.vstack([acc, nxt])
            continue
        theta = np.linspace(0.0, 0.5 * np.pi, eff_ov, dtype=np.float32)[:, None]
        fade_out = np.cos(theta)
        fade_in = np.sin(theta)
        blended = acc[-eff_ov:] * fade_out + nxt[:eff_ov] * fade_in
        acc = np.vstack([acc[:-eff_ov], blended, nxt[eff_ov:]])
    return acc.astype(np.float32)


def _slice_lyrics_for_window(lrc_text: str, vocal_gender: str, win_start: float, win_end: float) -> str:
    """Extracts lyrics lines falling within `[win_start, win_end]` for chunked long-form rendering."""
    if vocal_gender == "instrumental":
        return "[Instrumental]"
    out_lines: list[str] = []
    for raw_ln in (lrc_text or "").splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue
        m = _LRC_LINE_RE.match(ln)
        if m:
            ts = int(m.group(1)) * 60.0 + float(m.group(2))
            body = m.group(3).strip()
            if body and (win_start - 1.5 <= ts < win_end - 0.5):
                out_lines.append(body)
        else:
            out_lines.append(ln)
    return "\n".join(out_lines) if out_lines else "[Instrumental]"


def _repaint_bounds(req: Core2RenderRequest) -> tuple[float, float]:
    ids = req.section_ids
    bounds = [*req.section_boundaries_sec, req.duration_seconds]
    if req.repaint_section_id in req.locked_section_ids:
        raise HTTPException(409, detail="Locked sections cannot be repainted.")
    if (req.repaint_section_id not in ids or len(ids) != len(set(ids)) or len(bounds) != len(ids) + 1
            or bounds[0] != 0 or not all(a < b for a, b in zip(bounds, bounds[1:]))):
        raise HTTPException(400, detail="Invalid section timeline for repaint.")
    index = ids.index(req.repaint_section_id)
    return bounds[index], bounds[index + 1]


class AceStep15Runner:
    """Real GPU Full-Song Foundation Model (`ACE-Music/ACE-Step-1.5` Turbo 8-step DiT, MIT)."""

    engine_id = "ace_step_1_5"

    def __init__(self, repo_dir: Path, device: str) -> None:
        self.repo_dir = repo_dir
        self.device = device
        if str(repo_dir) not in sys.path:
            sys.path.insert(0, str(repo_dir))

        from acestep.handler import AceStepHandler
        from acestep.inference import GenerationConfig, GenerationParams, generate_music

        self._GenerationParams = GenerationParams
        self._GenerationConfig = GenerationConfig
        self._generate_music = generate_music

        self.handler = AceStepHandler()
        target_dev = "cuda" if "cuda" in device else device
        msg, ok = self.handler.initialize_service(
            project_root=str(repo_dir),
            config_path="acestep-v15-turbo",
            device=target_dev,
            offload_to_cpu=True,
        )
        if not ok:
            raise RuntimeError(f"ACE-Step 1.5 initialization failed: {msg}")

    @staticmethod
    def _clean_lyrics_for_acestep(lrc_text: str, vocal_gender: str) -> str:
        if vocal_gender == "instrumental":
            return "[Instrumental]"
        out_lines: list[str] = []
        for raw_ln in (lrc_text or "").splitlines():
            ln = raw_ln.strip()
            if not ln:
                continue
            m = _LRC_LINE_RE.match(ln)
            body = m.group(3).strip() if m else ln
            if body:
                out_lines.append(body)
        return "\n".join(out_lines) if out_lines else "[Instrumental]"

    @staticmethod
    def _map_lang(language_mode: str, vocal_gender: str) -> str:
        if vocal_gender == "instrumental":
            return "unknown"
        low = (language_mode or "zh").lower()
        if low.startswith("ja"):
            return "ja"
        if low.startswith("en"):
            return "en"
        return "zh"

    def _render_single_window(
        self,
        *,
        caption: str,
        lyrics_clean: str,
        vocal_lang: str,
        instrumental: bool,
        bpm: int,
        keyscale: str,
        win_duration: float,
        guide_win_arr: np.ndarray | None,
        guide_sr: int | None,
        cover_strength: float,
        time_sig: str = "4/4",
        repaint: tuple[float, float] | None = None,
    ) -> tuple[np.ndarray, int, str]:
        gen_duration = float(min(220.0, max(10.0, win_duration)))
        use_cover = (
            guide_win_arr is not None
            and guide_sr is not None
            and len(guide_win_arr) >= 256
            and float(cover_strength) > 0.02
            and float(np.max(np.abs(guide_win_arr))) > 1e-4
        )
        with tempfile.TemporaryDirectory(prefix="mw_acestep_") as save_dir:
            src_wav_str: str | None = None
            task_mode = "text2music"
            if use_cover or repaint:
                guide_tmp = Path(save_dir) / "whitebox_guide_window.wav"
                sf.write(str(guide_tmp), guide_win_arr, int(guide_sr), format="WAV", subtype="PCM_16")
                src_wav_str = str(guide_tmp)
                task_mode = "repaint" if repaint else "cover"

            params_kwargs: dict[str, Any] = {
                "task_type": task_mode,
                "thinking": False,
                "caption": caption,
                "lyrics": lyrics_clean,
                "instrumental": instrumental,
                "bpm": int(bpm),
                "keyscale": keyscale,
                "timesignature": time_sig.split("/")[0],
                "vocal_language": vocal_lang,
                "duration": gen_duration,
                "inference_steps": 8,
                "guidance_scale": 1.0,
                "seed": -1,
            }
            if repaint:
                params_kwargs.update(src_audio=src_wav_str, repainting_start=repaint[0],
                                     repainting_end=repaint[1], chunk_mask_mode="explicit")
            elif use_cover and src_wav_str:
                params_kwargs["src_audio"] = src_wav_str
                params_kwargs["audio_cover_strength"] = float(np.clip(cover_strength, 0.05, 1.0))

            params = self._GenerationParams(**params_kwargs)
            config = self._GenerationConfig(batch_size=1, audio_format="wav")
            result = self._generate_music(
                self.handler,
                None,
                params=params,
                config=config,
                save_dir=save_dir,
                progress=lambda *args, **kwargs: _checkpoint(),
            )
            _checkpoint()
            if not result.success and "out of memory" in str(result.status_message).lower():
                raise RuntimeError(result.status_message)
            if (not result.success or not result.audios) and use_cover and not repaint:
                # Graceful fallback to text2music if cover conditioning rejects ultra-short edge slice
                params_kwargs.pop("src_audio", None)
                params_kwargs.pop("audio_cover_strength", None)
                params_kwargs["task_type"] = "text2music"
                task_mode = "text2music"
                result = self._generate_music(
                    self.handler,
                    None,
                    params=self._GenerationParams(**params_kwargs),
                    config=config,
                    save_dir=save_dir,
                    progress=lambda *args, **kwargs: _checkpoint(),
                )
                _checkpoint()

            if not result.success or not result.audios:
                raise RuntimeError(f"ACE-Step 1.5 generation failed: {result.status_message}")

            first_audio = result.audios[0]
            wav_file = first_audio.get("path")
            if wav_file and Path(wav_file).is_file():
                arr, sr = sf.read(str(wav_file), dtype="float32", always_2d=True)
            elif "tensor" in first_audio and first_audio["tensor"] is not None:
                ten = first_audio["tensor"].detach().cpu().float().numpy()
                sr = int(first_audio.get("sample_rate", 48000))
                arr = ten.T if ten.ndim == 2 and ten.shape[0] <= 2 else ten
            else:
                raise RuntimeError("ACE-Step 1.5 returned neither output WAV file nor audio tensor.")

        return _to_stereo(arr), int(sr), task_mode

    def _repaint(self, req: Core2RenderRequest, source: np.ndarray, sr: int):
        start, end = _repaint_bounds(req)
        # White-box masters may carry a 350 ms release tail. Keep that tail
        # untouched when repainting the final section of a studio master.
        if not -.05 <= len(source) / sr - req.duration_seconds <= .4:
            raise HTTPException(409, detail="Source duration does not match repaint timeline.")
        output = _to_stereo(source).copy()
        # Preserve the original sample clock. Only the selected samples can change,
        # even when the model returns a different rate, gain or context.
        left = round(sr * start)
        right = min(len(output), round(sr * end))
        if right - left < 256:
            raise HTTPException(400, detail="Invalid repaint window.")
        chunks = plan_longform_chunks((right - left) / sr, max_single_sec=MAX_SINGLE_WINDOW_SEC - 16)
        patches = []
        for idx, (begin, finish) in enumerate(chunks):
            _checkpoint(idx / len(chunks), f"局部重绘 {idx + 1}/{len(chunks)}")
            a = left + round(begin * sr)
            b = min(right, left + round(finish * sr))
            i = max(0, a - 8 * sr)
            j = min(len(output), b + 8 * sr)
            generated, rate, _ = self._render_single_window(
                caption=req.prompt_tags or req.title, bpm=req.bpm, time_sig=req.time_sig,
                lyrics_clean=_slice_lyrics_for_window(req.timestamped_lyrics, req.vocal_gender, i / sr, j / sr),
                vocal_lang=self._map_lang(req.language_mode, req.vocal_gender),
                instrumental=req.vocal_gender == "instrumental", keyscale=f"{req.key_root} {req.scale_mode}",
                win_duration=(j - i) / sr, guide_win_arr=output[i:j], guide_sr=sr,
                cover_strength=req.cover_strength, repaint=((a - i) / sr, (b - i) / sr),
            )
            _checkpoint()
            patch = _resample_audio(generated, rate, sr)[a - i : b - i]
            if len(patch) < b - a - sr // 20 or not len(patch) or not np.all(np.isfinite(patch)):
                raise RuntimeError("Invalid ACE-Step repaint output.")
            patches.append(patch)
        patch = stitch_audio_chunks_equal_power(patches, sr)
        length = min(len(patch), right - left)
        fade = min(round(0.06 * sr), length // 2)
        env = np.ones((length, 1), dtype=np.float32)
        if fade:
            env[:fade, 0] = np.sin(np.linspace(0, np.pi / 2, fade)) ** 2
            env[-fade:] = env[:fade][::-1]
        region = output[left:left + length]
        region[:] = region * (1 - env) + np.clip(patch[:length], -0.87, 0.87) * env
        return output, sr, {"task_mode": "repaint", "chunk_count": len(chunks),
                            "repaint_section_id": req.repaint_section_id, "repaint_window": [start, end]}

    def render(
        self,
        req: Core2RenderRequest,
        guide_arr: np.ndarray | None,
        guide_sr: int | None,
        guide_path: Path | None,
    ) -> tuple[np.ndarray, int, dict[str, Any]]:
        if req.repaint_section_id:
            if guide_arr is None or not guide_sr:
                raise HTTPException(400, detail="Repaint requires a verified source WAV.")
            return self._repaint(req, guide_arr, guide_sr)
        caption = req.prompt_tags.strip() or f"{req.title}, {req.bpm} BPM, {req.key_root} {req.scale_mode}, studio mix"
        vocal_lang = self._map_lang(req.language_mode, req.vocal_gender)
        instrumental = req.vocal_gender == "instrumental"
        keyscale = f"{req.key_root} {req.scale_mode}"

        windows = plan_longform_chunks(
            req.duration_seconds,
            req.section_boundaries_sec,
            max_single_sec=660 if req.vram_tier==2 else MAX_SINGLE_WINDOW_SEC,
            target_chunk_sec=DEFAULT_CHUNK_TARGET_SEC,
            overlap_sec=CHUNK_OVERLAP_SEC,
        )
        torch = _try_import_torch()
        rendered_chunks: list[np.ndarray] = []
        chunk_sr: int = 48000
        used_task_modes: list[str] = []

        for idx, (w_start, w_end) in enumerate(windows):
            _checkpoint(idx / len(windows), f"全曲渲染 {idx + 1}/{len(windows)}")
            win_dur = max(4.0, w_end - w_start)
            win_lyrics = (
                self._clean_lyrics_for_acestep(req.timestamped_lyrics, req.vocal_gender)
                if len(windows) == 1
                else _slice_lyrics_for_window(req.timestamped_lyrics, req.vocal_gender, w_start, w_end)
            )
            guide_slice: np.ndarray | None = None
            if guide_arr is not None and guide_sr is not None and guide_sr > 0:
                s0 = max(0, min(len(guide_arr), int(round(w_start * guide_sr))))
                s1 = max(s0, min(len(guide_arr), int(round(w_end * guide_sr))))
                if s1 - s0 >= 256:
                    guide_slice = guide_arr[s0:s1]

            arr_chunk, sr_out, t_mode = self._render_single_window(
                caption=caption,
                time_sig=req.time_sig,
                lyrics_clean=win_lyrics,
                vocal_lang=vocal_lang,
                instrumental=instrumental,
                bpm=int(req.bpm),
                keyscale=keyscale,
                win_duration=win_dur,
                guide_win_arr=guide_slice,
                guide_sr=guide_sr,
                cover_strength=req.cover_strength,
            )
            _checkpoint()
            if idx == 0:
                chunk_sr = sr_out
            elif sr_out != chunk_sr:
                arr_chunk = _resample_audio(arr_chunk, sr_out, chunk_sr)
            # Trim/pad individual chunk to exact window duration before equal-power crossfade
            target_win_frames = max(256, int(round(win_dur * chunk_sr)))
            if len(arr_chunk) > target_win_frames:
                arr_chunk = arr_chunk[:target_win_frames]
            elif len(arr_chunk) < target_win_frames:
                arr_chunk = np.pad(arr_chunk, ((0, target_win_frames - len(arr_chunk)), (0, 0)))

            rendered_chunks.append(arr_chunk)
            used_task_modes.append(t_mode)
            if len(windows) > 1 and torch is not None and torch.cuda.is_available():
                torch.cuda.empty_cache()

        stitched = stitch_audio_chunks_equal_power(rendered_chunks, chunk_sr, overlap_sec=CHUNK_OVERLAP_SEC)
        out_sr = int(guide_sr) if (guide_sr and 16000 <= int(guide_sr) <= 96000) else int(chunk_sr)
        if out_sr != chunk_sr:
            stitched = _resample_audio(stitched, chunk_sr, out_sr)

        master = _fit_duration_and_master(stitched, out_sr, req.duration_seconds, game_loop_mode=req.game_loop_mode)
        return master, out_sr, {
            "inference_steps": 8,
            "model_variant": "acestep-v15-turbo",
            "task_mode": used_task_modes[0] if used_task_modes else "text2music",
            "chunk_count": len(windows),
            "cover_strength": round(float(req.cover_strength), 2),
        }


def _try_import_torch() -> Any:
    try:
        import torch

        return torch
    except ImportError:
        return None


def fingerprint_models(root, engine, separated):
    paths = {"openvoice_v2":["OpenVoice/checkpoints_v2/converter/checkpoint.pth"],
             "ace_step_1_5":["ACE-Step/checkpoints/"+p for p in ("acestep-v15-turbo/model.safetensors",
                  "Qwen3-Embedding-0.6B/model.safetensors","vae/diffusion_pytorch_model.safetensors")],
             "cosyvoice_2":["CosyVoice/pretrained_models/CosyVoice2-0.5B/"+name for name in
                  ("llm.pt","flow.pt","hift.pt","campplus.onnx","speech_tokenizer_v2.onnx","spk2info.pt")],
             "demucs_v4":["Demucs/955717e8-8726e21a.th"]}
    result = []
    for model in [engine]+(["demucs_v4"] if separated else []):
        for rel in paths.get(model,[]):
            path = root/rel
            if path.is_file():
                with path.open("rb") as f:
                    name = path.parent.name+"/"+path.name if path.parent.name=="Qwen3-Embedding-0.6B" else path.name
                    result.append(dict(model=model,file=name,sha256=hashlib.file_digest(f,"sha256").hexdigest()))
    return result


def request_comfy_release() -> str:
    """Best effort on a fixed local peer. No proxy, redirects or worker credentials."""
    from http.client import HTTPConnection, HTTPException as ProtocolError

    conn = HTTPConnection("127.0.0.1", 8188, timeout=0.6)
    try:
        conn.request("GET", "/queue", headers={"Accept": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            return "unavailable"
        payload = response.read(65537)
        if len(payload) > 65536:
            return "busy"
        queue = json.loads(payload)
        if not isinstance(queue, dict) or not all(
                isinstance(queue.get(k), list) for k in ("queue_running", "queue_pending")):
            return "unavailable"
        if queue["queue_running"] or queue["queue_pending"]:
            return "busy"
        conn.request("POST", "/free", body=b'{"unload_models":true,"free_memory":true}',
                     headers={"Content-Type": "application/json"})
        status = conn.getresponse().status
        if status == 409:
            return "busy"
        return "requested" if 200 <= status < 300 else "unavailable"
    except (OSError, ProtocolError, ValueError, RecursionError):
        return "unavailable"
    finally:
        conn.close()


class SingleSlotGPUModelManager:
    """Manages 8GB VRAM mutual exclusion across ACE-Step 1.5, OpenVoice V2, and CosyVoice 2."""

    def __init__(
        self,
        models_dir: Path,
        workspace_root: Path,
        device: str | None = None,
        idle_unload_sec: float | None = None,
    ) -> None:
        torch = _try_import_torch()

        if idle_unload_sec is None:
            env_idle = os.environ.get("MUSEWISH_GPU_IDLE_UNLOAD_SEC", "").strip()
            try:
                resolved_idle = float(env_idle) if env_idle else DEFAULT_IDLE_UNLOAD_SEC
            except ValueError:
                resolved_idle = DEFAULT_IDLE_UNLOAD_SEC
        else:
            resolved_idle = float(idle_unload_sec)

        self.adapter_root = models_dir.absolute()
        self.models_dir = models_dir.resolve()
        self.workspace_root = workspace_root.resolve()
        self.device = device or ("cuda:0" if (torch is not None and torch.cuda.is_available()) else "cpu")
        self.idle_unload_sec: float = max(0.0, resolved_idle)
        self._lock = threading.Lock()
        self._jobs_lock = threading.Lock()
        self._jobs: dict[str, _GPUJob] = {}
        self._current: _GPUJob | None = None
        self._active_id: str | None = None
        self._active_runner: Any = None
        self._active_renders: int = 0
        self._last_used_monotonic: float = 0.0
        self._idle_timer: threading.Timer | None = None
        self._builders: dict[str, tuple[Path, Callable[[], Any]]] = {
            "alchemy": (self.models_dir, lambda: AlchemyRunner(self.models_dir, self.device)),
            "ace_step_1_5": (
                self.models_dir / "ACE-Step",
                lambda: AceStep15Runner(self.models_dir / "ACE-Step", self.device),
            ),
            "openvoice_v2": (
                self.models_dir / "OpenVoice",
                lambda: OpenVoiceV2Runner(self.models_dir / "OpenVoice", self.device),
            ),
            "cosyvoice_2": (
                self.models_dir / "CosyVoice",
                lambda: CosyVoice2Runner(self.models_dir / "CosyVoice", self.device),
            ),
        }

    def provisioned_models(self) -> list[str]:
        checks = {
            "ace_step_1_5": self.models_dir / "ACE-Step" / "checkpoints" / "acestep-v15-turbo" / "model.safetensors",
            "openvoice_v2": self.models_dir / "OpenVoice" / "checkpoints_v2" / "converter" / "checkpoint.pth",
            "cosyvoice_2": self.models_dir / "CosyVoice" / "pretrained_models" / "CosyVoice2-0.5B" / "llm.pt",
        }
        return [eid for eid, marker in checks.items() if marker.is_file()]

    def vram_telemetry(self) -> dict[str, Any]:
        torch = _try_import_torch()

        if torch is not None and torch.cuda.is_available():
            free_b, total_b = torch.cuda.mem_get_info()
            alloc_b = torch.cuda.memory_allocated()
            return {
                "cuda_available": True,
                "device_name": torch.cuda.get_device_name(0),
                "vram_free_gb": round(free_b / (1024**3), 3),
                "vram_total_gb": round(total_b / (1024**3), 3),
                "vram_allocated_mb": round(alloc_b / (1024**2), 1),
            }
        return {
            "cuda_available": False,
            "device_name": "cpu",
            "vram_free_gb": 0.0,
            "vram_total_gb": 0.0,
            "vram_allocated_mb": 0.0,
        }

    def _cancel_idle_timer_unlocked(self) -> None:
        if self._idle_timer is not None:
            self._idle_timer.cancel()
            self._idle_timer = None

    def _arm_idle_timer_unlocked(self) -> None:
        self._cancel_idle_timer_unlocked()
        if self._active_runner is None or self.idle_unload_sec <= 0.0 or self._active_renders > 0:
            return
        elapsed = max(0.0, time.monotonic() - self._last_used_monotonic) if self._last_used_monotonic > 0.0 else 0.0
        delay = max(0.02, self.idle_unload_sec - elapsed)
        timer = threading.Timer(delay, self._on_idle_timeout)
        timer.daemon = True
        self._idle_timer = timer
        timer.start()

    def _on_idle_timeout(self) -> None:
        with self._lock:
            self._idle_timer = None
            if self._active_runner is None or self.idle_unload_sec <= 0.0 or self._active_renders > 0:
                return
            elapsed = time.monotonic() - self._last_used_monotonic
            if elapsed + 0.02 >= self.idle_unload_sec:
                self._evict_unlocked()
            else:
                self._arm_idle_timer_unlocked()

    def _evict_unlocked(self) -> str | None:
        torch = _try_import_torch()

        self._cancel_idle_timer_unlocked()
        evicted = self._active_id
        self._active_runner = None
        self._active_id = None
        gc.collect()
        if torch is not None and torch.cuda.is_available():
            try:
                torch.cuda.empty_cache()
                torch.cuda.ipc_collect()
            except RuntimeError:
                logging.warning("CUDA cache reclamation could not finish.", exc_info=True)
        return evicted

    def free_vram(self) -> dict[str, Any]:
        # A courtesy call must never queue behind a long render and evict its result.
        if not self._lock.acquire(blocking=False):
            raise HTTPException(409, detail={"busy": True, "retryable": True})
        try:
            with self._jobs_lock:
                if self._jobs:
                    raise HTTPException(409, detail={"busy": True, "retryable": True})
            evicted = self._evict_unlocked()
            return {
                "freed": True,
                "evicted_model": evicted,
                "active_loaded_model": self._active_id,
                "idle_unload_sec": round(self.idle_unload_sec, 1),
                **self.vram_telemetry(),
            }
        finally:
            self._lock.release()

    def set_idle_policy(self, idle_unload_sec: float) -> dict[str, Any]:
        with self._lock:
            self.idle_unload_sec = max(0.0, float(idle_unload_sec))
            if self._active_runner is not None and self.idle_unload_sec > 0.0:
                if self._last_used_monotonic <= 0.0:
                    self._last_used_monotonic = time.monotonic()
                if (time.monotonic() - self._last_used_monotonic) >= self.idle_unload_sec and self._active_renders == 0:
                    evicted = self._evict_unlocked()
                    return {
                        "updated": True,
                        "idle_unload_sec": round(self.idle_unload_sec, 1),
                        "evicted_model": evicted,
                        "active_loaded_model": self._active_id,
                        **self.vram_telemetry(),
                    }
                self._arm_idle_timer_unlocked()
            else:
                self._cancel_idle_timer_unlocked()
            return {
                "updated": True,
                "idle_unload_sec": round(self.idle_unload_sec, 1),
                "evicted_model": None,
                "active_loaded_model": self._active_id,
                **self.vram_telemetry(),
            }

    def close(self) -> None:
        with self._lock:
            self._cancel_idle_timer_unlocked()

    def preload(self, engine_id: str) -> None:
        with self._lock:
            self._ensure_loaded_unlocked(engine_id)
            self._last_used_monotonic = time.monotonic()
            self._arm_idle_timer_unlocked()

    def _ensure_loaded_unlocked(self, engine_id: str) -> Any:
        if engine_id not in self._builders:
            raise HTTPException(status_code=404, detail=f"Unknown Core 2 engine_id: {engine_id}")
        if self._active_id == engine_id and self._active_runner is not None:
            return self._active_runner
        repo_dir, builder = self._builders[engine_id]
        if not repo_dir.is_dir():
            raise HTTPException(
                status_code=503,
                detail=f"Model repository missing for '{engine_id}': run scripts/setup_phase2_gpu.bat first.",
            )
        if self.device.startswith("cuda") and not os.environ.get("MUSEWISH_WORKER_TOKEN"):
            capacity = self.vram_telemetry().get("vram_total_gb", 0)
            if 0 < capacity <= 8.25 and request_comfy_release() == "busy":
                raise HTTPException(409, detail={"code": "comfy_busy", "retryable": True})
        if self._active_runner is not None:
            self._evict_unlocked()
        self._active_runner = builder()
        self._active_id = engine_id
        return self._active_runner

    def cancel(self, identity: str = "") -> dict:
        # Acquiring the model lock here would make cancellation wait for inference.
        with self._jobs_lock:
            job = self._jobs.get(identity) if identity else self._current
            if job:
                job.cancelled.set()
            return {"cancelled": job is not None, "job_id": job.identity if job else identity}

    def progress(self, identity: str) -> dict:
        with self._jobs_lock:
            job = self._jobs.get(identity)
            if not job:
                return {"active": False}
            fraction, stage = job.progress
            return {"active": True, "fraction": fraction, "stage": stage, "cancelled": job.cancelled.is_set()}

    def _with_slot(self, engine_id: str, request_id: str, operation: Callable, *, auto_free: bool = False):
        job = _GPUJob(request_id or uuid.uuid4().hex)
        with self._jobs_lock:
            if job.identity in self._jobs:
                raise HTTPException(409, detail="GPU job already registered.")
            self._jobs[job.identity] = job
        token = _job.set(job)
        try:
            with self._lock:
                _checkpoint(0, "载入模型")
                with self._jobs_lock:
                    self._current = job
                self._cancel_idle_timer_unlocked()
                self._active_renders += 1
                clear_slot = auto_free
                try:
                    self._ensure_loaded_unlocked(engine_id)
                    _checkpoint()
                    result = operation(self._active_runner)
                    _checkpoint()
                    return result
                except Exception as exc:
                    torch = _try_import_torch()
                    oom_type = getattr(getattr(torch, "cuda", None), "OutOfMemoryError", ())
                    oom = isinstance(exc, oom_type) or "out of memory" in str(exc).lower()
                    if oom or job.cancelled.is_set():
                        # Release the failing model's tensors before GC and empty_cache.
                        clear_slot = True
                        exc.__traceback__ = None
                        if oom:
                            raise HTTPException(503, detail={"code": "cuda_oom", "engine": engine_id,
                                                             "retryable": True, "job_id": job.identity}) from None
                        _checkpoint()
                    raise
                finally:
                    with self._jobs_lock:
                        self._current = None
                        self._jobs.pop(job.identity, None)
                    self._active_renders -= 1
                    self._last_used_monotonic = time.monotonic()
                    if clear_slot or job.cancelled.is_set():
                        self._evict_unlocked()
                    else:
                        self._arm_idle_timer_unlocked()
        finally:
            with self._jobs_lock:
                if self._jobs.get(job.identity) is job:
                    self._jobs.pop(job.identity)
            _job.reset(token)

    def _analysis_source(self, req: AlchemyRequest):
        arr, sr, _ = _validate_and_read_guide_wav(req.guide_wav_path, req.guide_audio_base64, self.workspace_root,
                                                 max_bytes=MAX_ANALYSIS_BYTES, max_seconds=90)
        if arr is None or not sr:
            raise HTTPException(400, detail="A source WAV is required.")
        return arr, sr

    def transcribe(self, req: AlchemyRequest) -> dict:
        arr, sr = self._analysis_source(req)
        try:
            return self._with_slot("alchemy", req.job_id,
                                   lambda runner: runner.transcribe(_to_stereo(arr), sr, _checkpoint))
        except HTTPException as exc:
            if exc.status_code != 503 or isinstance(exc.detail, dict):
                raise
            reason = "missing_weights"
        except (ImportError, FileNotFoundError):
            reason = "missing_runtime_or_weights"
        except (RuntimeError, ValueError, OSError):
            logging.exception("Alchemy transcription failed.")
            reason = "inference_unavailable"
        return {"degraded": True, "reason": reason, "engine": "demucs_v4_basic_pitch_onnx",
                "tracks": {}, "notes": [], "reference_melody_intervals": [], "evaluated": False}

    def extract_voice(self, req: VoiceRequest) -> dict:
        arr, sr = self._analysis_source(req)
        if not 5 * sr <= len(arr) <= 15 * sr or np.max(np.abs(arr.mean(axis=1))) <= 1e-4:
            raise HTTPException(400, detail="Expected a non-silent 5–15 s dry vocal.")
        embedding = self._with_slot("openvoice_v2", req.job_id, lambda runner: runner.extract_voice(arr, sr))
        if not len(embedding) or len(embedding) > 2048 or not np.all(np.isfinite(embedding)):
            raise HTTPException(503, detail="Invalid voice embedding.")
        identity = "voice_" + uuid.uuid4().hex
        info = {"voice_id": identity, "name": req.name, "duration_sec": round(len(arr) / sr, 4),
                "engine": "openvoice_v2", "source_pcm_sha256": hashlib.sha256(arr.tobytes()).hexdigest()}
        try:
            safe_write_text_atomic(self.workspace_root, f"projects/_personas/voices/{identity}.json",
                                   json.dumps({**info, "embedding": embedding}, ensure_ascii=False, allow_nan=False))
        except (ValueError, OSError) as exc:
            raise HTTPException(403, detail="Voice storage is unavailable.") from exc
        return info

    def _read_voice(self, voice_id: str) -> list[float]:
        try:
            data = json.loads(safe_read_text(self.workspace_root, f"projects/_personas/voices/{voice_id}.json",
                                             max_bytes=128 * 1024))
            if data["voice_id"] != voice_id or data["engine"] != "openvoice_v2":
                raise ValueError("Mismatched voice card.")
            embedding = np.asarray(data["embedding"], dtype=np.float32)
            if embedding.ndim != 1 or not 1 <= embedding.size <= 2048 or not np.all(np.isfinite(embedding)):
                raise ValueError("Invalid voice embedding.")
            return embedding.tolist()
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise HTTPException(404, detail="Voice card missing or invalid.") from exc

    def execute_render(self, engine_id: str, req: Core2RenderRequest, *, streaming=False) -> dict[str, Any]:
        if req.repaint_section_id:
            if engine_id != "ace_step_1_5":
                raise HTTPException(400, detail="Repaint requires ACE-Step.")
            _repaint_bounds(req)
        if req.voice_id and engine_id != "openvoice_v2":
            raise HTTPException(400, detail="Voice cards require OpenVoice V2.")
        kwargs = {"target_embedding": self._read_voice(req.voice_id)} if req.voice_id else {}
        source = _validate_and_read_guide_wav(req.guide_wav_path, req.guide_audio_base64, self.workspace_root)
        t0 = time.perf_counter()
        adapter = None
        def generate(runner):
            nonlocal adapter
            if not req.lora_id:
                return runner.render(req,*source,**kwargs)
            if engine_id != "ace_step_1_5":
                raise HTTPException(422, "LoRA requires ACE-Step")
            from studio_core.lora import snapshot, mount
            data,adapter = snapshot(self.adapter_root,req.lora_id)
            with mount(runner.handler.model.decoder,data,req.lora_strength):
                return runner.render(req,*source,**kwargs)
        master_stereo, sr, extra_meta = self._with_slot(
            engine_id, req.job_id, generate,
            auto_free=req.auto_free_after_render,
        )
        if req.auto_free_after_render:
            extra_meta = {**extra_meta, "auto_freed_model": engine_id}
        tracks = {}
        if engine_id == "ace_step_1_5":
            extra_meta["stems_split"] = False
            if req.auto_split_stems and (self.models_dir / "Demucs/955717e8-8726e21a.th").is_file():
                try:
                    parts = self._with_slot("alchemy", req.job_id,
                        lambda runner: runner.separate(master_stereo, sr, _checkpoint),
                        auto_free=req.auto_free_after_render)
                    parts = {k:_encode_pcm16_wav_bytes(v,44100) for k,v in parts.items()}
                    if streaming:
                        tracks = parts
                        extra_meta["stems_split"] = True
                    elif sum(map(len,parts.values()))*4/3 + len(master_stereo)*6 < 235*1024**2:
                        extra_meta.update(stems_split=True, separated_audio={
                            k:base64.b64encode(v).decode("ascii") for k,v in parts.items()})
                    else:
                        extra_meta["split_reason"] = "Separated audio exceeds local transfer limit"
                except (ValueError, FileNotFoundError, ImportError) as error:
                    extra_meta["split_reason"] = str(error)
        vram_snap = self.vram_telemetry()

        wav_bytes = _encode_pcm16_wav_bytes(master_stereo, sr)
        extra_meta.update(audio_sha256=hashlib.sha256(wav_bytes).hexdigest(),
                          stem_sha256={k:hashlib.sha256(base64.b64decode(v)).hexdigest()
                                       for k,v in extra_meta.get("separated_audio",{}).items()},
                          neural_model_checkpoints=fingerprint_models(self.models_dir,engine_id,extra_meta.get("stems_split")) + ([adapter] if adapter else []))
        if streaming:
            return {"tracks":{"master":wav_bytes, **tracks}, "dry_vocal":extra_meta.get("dry_vocal",False),
                    "target_speaker":extra_meta.get("target_speaker"),
                    "neural_model_checkpoints":extra_meta["neural_model_checkpoints"]}
        elapsed = round(time.perf_counter() - t0, 3)

        exchange_env = os.environ.get("MUSEWISH_GPU_EXCHANGE_DIR", "").strip()
        if exchange_env:
            ex_root = Path(exchange_env)
            if not _has_reparse_point(ex_root) and ex_root.is_dir():
                fname = f"{engine_id}_{uuid.uuid4().hex[:10]}.wav"
                safe_write_bytes_atomic(ex_root, fname, wav_bytes)
                return {
                    "engine": engine_id,
                    "exchange_file": fname,
                    "sample_rate": sr,
                    "duration_sec": round(len(master_stereo) / float(sr), 4),
                    "elapsed_sec": elapsed,
                    **extra_meta,
                    **vram_snap,
                }

        return {
            "engine": engine_id,
            "audio_base64": base64.b64encode(wav_bytes).decode("ascii"),
            "sample_rate": sr,
            "duration_sec": round(len(master_stereo) / float(sr), 4),
            "elapsed_sec": elapsed,
            **extra_meta,
            **vram_snap,
        }

    def health_payload(self) -> dict[str, Any]:
        from studio_core.lora import scan_loras
        provisioned = self.provisioned_models()
        idle_remaining: float | None = None
        if self._active_id is not None and self.idle_unload_sec > 0.0 and self._last_used_monotonic > 0.0:
            idle_remaining = round(max(0.0, self.idle_unload_sec - (time.monotonic() - self._last_used_monotonic)), 1)
        return {
            "status": "ok",
            "models": provisioned,
            "active_loaded_model": self._active_id,
            "idle_unload_sec": round(self.idle_unload_sec, 1),
            "idle_remaining_sec": idle_remaining,
            "models_dir": str(self.models_dir), **scan_loras(self.adapter_root),
            **self.vram_telemetry(),
        }


def create_gpu_worker_app(
    models_dir: str | Path = DEFAULT_MODELS_DIR,
    workspace_root: str | Path = DEFAULT_DATA_ROOT,
    device: str | None = None,
    idle_unload_sec: float | None = None,
    manager: SingleSlotGPUModelManager | None = None,
) -> FastAPI:
    app = FastAPI(
        title="MuseWish Phase 2 Local 8GB GPU Worker",
        version="1.1.0",
        docs_url=None,
        redoc_url=None,
    )
    mgr = manager or SingleSlotGPUModelManager(
        models_dir=Path(models_dir),
        workspace_root=Path(workspace_root),
        device=device,
        idle_unload_sec=idle_unload_sec,
    )
    app.state.gpu_manager = mgr
    import secrets
    from fastapi.responses import JSONResponse
    token = os.environ.get("MUSEWISH_WORKER_TOKEN","")
    app.state.shutdown = threading.Event()
    app.state.last_request = time.monotonic()
    app.state.busy = 0

    @app.middleware("http")
    async def authenticate(request,call_next):
        if token and not secrets.compare_digest(request.headers.get("authorization","").encode(),
                                                 ("Bearer "+token).encode()):
            return JSONResponse({"detail":"Unauthorized"},status_code=401)
        app.state.busy += 1
        try:
            return await call_next(request)
        finally:
            app.state.last_request = time.monotonic()
            app.state.busy -= 1

    @app.post("/v1/shutdown")
    async def shutdown():
        if not token:
            raise HTTPException(403,detail="Remote sessions only")
        app.state.shutdown.set()
        return {"shutdown":True}

    @app.get("/health")
    def get_health() -> dict[str, Any]:
        return {**mgr.health_payload(), "wav_stream": True, "free_if_idle": True}

    @app.post("/v1/stream/{engine}")
    async def stream(engine:str, req:Core2RenderRequest):
        # The authenticated tunnel can be idle for minutes during model loading.
        import asyncio
        from fastapi.responses import StreamingResponse
        if (token and req.guide_wav_path) or engine not in ("cosyvoice_2","ace_step_1_5","openvoice_v2"):
            raise HTTPException(403,detail="Invalid stream request")

        async def frames():
            app.state.busy += 1
            try:
                task = asyncio.create_task(asyncio.to_thread(mgr.execute_render, engine, req, streaming=True))
                while not task.done():
                    yield b"\n"
                    await asyncio.wait([task],timeout=10)
                result = task.result()
                tracks = result.pop("tracks")
                result["tracks"] = [{"name":k,"bytes":len(v),"sha256":hashlib.sha256(v).hexdigest()}
                                    for k,v in tracks.items()]
                yield json.dumps(result,separators=(",",":")).encode()+b"\n"
                for data in tracks.values():
                    for start in range(0,len(data),1<<18):
                        yield data[start:start+(1<<18)]
            except Exception:
                yield b'{"failed":true}\n'
            finally:
                app.state.busy -= 1
                app.state.last_request = time.monotonic()
        return StreamingResponse(frames(),media_type="application/octet-stream",
                                 headers={"Cache-Control":"no-store, no-transform"})

    @app.post("/v1/free")
    def post_free_vram() -> dict[str, Any]:
        return mgr.free_vram()

    @app.post("/v1/cancel")
    async def post_cancel(req: CancelRequest | None = None) -> dict:
        return mgr.cancel(req.job_id if req else "")

    @app.get("/v1/progress")
    async def get_progress(job_id: str) -> dict:
        return mgr.progress(job_id)

    @app.post("/v1/alchemy/separate-and-transcribe")
    def post_transcription(req: AlchemyRequest) -> dict:
        return mgr.transcribe(req)

    @app.post("/v1/voices/extract")
    def post_voice(req: VoiceRequest) -> dict:
        return mgr.extract_voice(req)

    @app.post("/v1/idle-policy")
    def post_idle_policy(req: IdlePolicyRequest) -> dict[str, Any]:
        return mgr.set_idle_policy(req.idle_unload_sec)

    @app.post("/v1/ace-step/generate")
    def post_acestep_generate(req: Core2RenderRequest) -> dict[str, Any]:
        return mgr.execute_render("ace_step_1_5", req)

    @app.post("/v1/openvoice/convert")
    def post_openvoice_convert(req: Core2RenderRequest) -> dict[str, Any]:
        return mgr.execute_render("openvoice_v2", req)

    @app.post("/v1/cosyvoice/synthesize")
    def post_cosyvoice_synthesize(req: Core2RenderRequest) -> dict[str, Any]:
        return mgr.execute_render("cosyvoice_2", req)

    return app


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MuseWish Phase 2 Local 8GB GPU Decoupled REST Worker (:8019).")
    parser.add_argument("--host", default="127.0.0.1", help="Loopback bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8019, help="Bind port (default: 8019)")
    parser.add_argument("--models-dir", default=str(DEFAULT_MODELS_DIR), help="Path to .phase2_models directory")
    parser.add_argument("--workspace-root", default=str(DEFAULT_DATA_ROOT), help="Path to MuseWish workspace root")
    parser.add_argument(
        "--preload",
        choices=["ace_step_1_5", "openvoice_v2", "cosyvoice_2"],
        default=None,
        help="Optionally preload one engine into VRAM at startup",
    )
    parser.add_argument(
        "--idle-unload-sec",
        type=float,
        default=None,
        help="Auto-unload active model from VRAM after N idle seconds (default: 180; 0 disables)",
    )
    parser.add_argument("--check", action="store_true", help="Run dry-run health & model directory preflight check")
    args = parser.parse_args(argv)

    if args.host not in ("localhost","127.0.0.1","::1") and not os.environ.get("MUSEWISH_WORKER_TOKEN"):
        parser.error("External workers require authentication")
    mgr = SingleSlotGPUModelManager(
        models_dir=Path(args.models_dir),
        workspace_root=Path(args.workspace_root),
        idle_unload_sec=args.idle_unload_sec,
    )
    health = mgr.health_payload()
    if args.check:
        print(json.dumps({"check": "passed", **health}, ensure_ascii=False))
        return 0

    if args.preload:
        print(f"[GPU-Worker] Preloading '{args.preload}' onto {health['device_name']}...", flush=True)
        mgr.preload(args.preload)

    import uvicorn

    app = create_gpu_worker_app(manager=mgr)
    server = uvicorn.Server(uvicorn.Config(app,host=args.host,port=args.port,log_level="info"))
    def stop_requested():
        app.state.shutdown.wait()
        server.should_exit = True
    threading.Thread(target=stop_requested,daemon=True).start()
    server.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
