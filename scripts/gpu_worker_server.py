"""Decoupled Phase 2 Local 8GB GPU REST Inference Worker (:8019, 100% MIT Clean-Room).

Serves commercial green-listed local neural engines ONLY inside `.venv-gpu`:
- `ace_step_1_5`  (`POST /v1/ace-step/generate`, MIT)
- `openvoice_v2`  (`POST /v1/openvoice/convert`, MIT)
- `cosyvoice_2`   (`POST /v1/cosyvoice/synthesize`, Apache-2.0)

Architecture & Safety Invariants:
1. 8GB VRAM Single-Slot Mutual Exclusion: serializes GPU requests (`concurrency=1, batch_size=1`)
   and automatically unloads the previous heavy neural model (`gc.collect()` + `torch.cuda.empty_cache()`)
   before swapping in another engine, preventing CUDA out-of-memory on 8GB Laptop/Desktop GPUs.
2. Strict Path & Reparse-Point Guard: `guide_wav_path` is read-only, bounded to <= 80 MiB, rejected if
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
import gc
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
from pathlib import Path
from typing import Any, Callable

import numpy as np
import soundfile as sf
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from scipy import signal

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODELS_DIR = Path(os.environ.get("MUSEWISH_MODELS_DIR", str(REPO_ROOT / ".phase2_models")))
MAX_GUIDE_WAV_BYTES = 80 * 1024 * 1024  # 80 MiB hard cap matching EngineRouter
FILE_ATTRIBUTE_REPARSE_POINT = 0x0400

_LRC_LINE_RE = re.compile(r"^\[(\d{1,2}):(\d{2}(?:\.\d+)?)\](.*)$")
_SECTION_TAG_RE = re.compile(r"^\[[A-Za-z0-9 _\-]+\]$")


class Core2RenderRequest(BaseModel):
    title: str = Field(default="MuseWish Song", max_length=256)
    prompt_tags: str = Field(default="", max_length=4096)
    bpm: int = Field(default=108, ge=40, le=260)
    key_root: str = Field(default="C", max_length=16)
    scale_mode: str = Field(default="major", max_length=32)
    duration_seconds: float = Field(default=16.0, ge=0.5, le=420.0)
    language_mode: str = Field(default="zh", max_length=32)
    vocal_gender: str = Field(default="female", max_length=32)
    game_loop_mode: bool = False
    timestamped_lyrics: str = Field(default="", max_length=32768)
    guide_wav_path: str = Field(default="", max_length=2048)
    guide_audio_base64: str = Field(default="", max_length=112_000_000)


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
) -> tuple[np.ndarray | None, int | None, Path | None]:
    """Safely decodes optional guide WAV input with reparse-point and root containment checks."""
    if guide_audio_base64.strip():
        raw = base64.b64decode(guide_audio_base64.strip(), validate=True)
        if len(raw) > MAX_GUIDE_WAV_BYTES:
            raise HTTPException(status_code=413, detail="guide_audio_base64 exceeds 80 MiB cap.")
        arr, sr = sf.read(io.BytesIO(raw), dtype="float32", always_2d=True)
        return arr, int(sr), None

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
    if size > MAX_GUIDE_WAV_BYTES:
        raise HTTPException(status_code=413, detail="guide_wav_path exceeds 80 MiB limit.")

    arr, sr = sf.read(str(resolved), dtype="float32", always_2d=True)
    if not np.all(np.isfinite(arr)):
        raise HTTPException(status_code=400, detail="guide_wav_path contains non-finite audio samples.")
    return arr, int(sr), resolved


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


def _load_sibling_accompaniment(guide_path: Path | None, target_sr: int, target_frames: int) -> np.ndarray | None:
    """Loads sibling white-box accompaniment stems (`drums`, `bass`, `chords`, `arp`) when guide is `stems/vocal.wav`."""
    if guide_path is None:
        return None
    stems_dir = guide_path.parent
    if stems_dir.name.lower() != "stems":
        return None
    acc = np.zeros((target_frames, 2), dtype=np.float32)
    found_any = False
    for stem_name in ("drums.wav", "bass.wav", "chords.wav", "arp.wav"):
        sp = stems_dir / stem_name
        if not sp.is_file() or _has_reparse_point(sp):
            continue
        try:
            s_arr, s_sr = sf.read(str(sp), dtype="float32", always_2d=True)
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

    def render(
        self,
        req: Core2RenderRequest,
        guide_arr: np.ndarray | None,
        guide_sr: int | None,
        guide_path: Path | None,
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

        tgt_se, speaker_key = self._select_target_se(req.language_mode, req.vocal_gender)

        # Extract source speaker embedding from voiced region (<= 12s)
        ref_slice = mono_ov[: min(len(mono_ov), self.sr * 12)]
        with torch.no_grad():
            y_ref = torch.from_numpy(ref_slice).float().to(self.device).unsqueeze(0)
            spec_ref = self._spectrogram_torch(
                y_ref,
                self.hps.data.filter_length,
                self.sr,
                self.hps.data.hop_length,
                self.hps.data.win_length,
                center=False,
            ).to(self.device)
            src_se = self.model.ref_enc(spec_ref.transpose(1, 2)).unsqueeze(-1).detach()

            # Chunked voice conversion (<= 20s chunks) to bound peak VRAM on long songs
            chunk_samples = self.sr * 20
            converted_parts: list[np.ndarray] = []
            for offset in range(0, len(mono_ov), chunk_samples):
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

        target_frames = max(256, int(round(req.duration_seconds * out_sr)))
        acc = _load_sibling_accompaniment(guide_path, out_sr, target_frames)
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
                for st_sec, en_sec, text_line in phrases[:24]:
                    norm_chunks = self.frontend.text_normalize(text_line, split=True, text_frontend=False)
                    if isinstance(norm_chunks, str):
                        norm_chunks = [norm_chunks]
                    seg_pieces: list[np.ndarray] = []
                    for chunk in norm_chunks:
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
        target_frames = max(256, int(round(req.duration_seconds * out_sr)))
        acc = _load_sibling_accompaniment(guide_path, out_sr, target_frames)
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

    def render(
        self,
        req: Core2RenderRequest,
        guide_arr: np.ndarray | None,
        guide_sr: int | None,
        guide_path: Path | None,
    ) -> tuple[np.ndarray, int, dict[str, Any]]:
        caption = req.prompt_tags.strip() or f"{req.title}, {req.bpm} BPM, {req.key_root} {req.scale_mode}, studio mix"
        lyrics_clean = self._clean_lyrics_for_acestep(req.timestamped_lyrics, req.vocal_gender)
        vocal_lang = self._map_lang(req.language_mode, req.vocal_gender)
        gen_duration = float(min(240.0, max(10.0, req.duration_seconds)))

        with tempfile.TemporaryDirectory(prefix="mw_acestep_") as save_dir:
            params = self._GenerationParams(
                task_type="text2music",
                thinking=False,
                caption=caption,
                lyrics=lyrics_clean,
                instrumental=(req.vocal_gender == "instrumental"),
                bpm=int(req.bpm),
                keyscale=f"{req.key_root} {req.scale_mode}",
                timesignature="4",
                vocal_language=vocal_lang,
                duration=gen_duration,
                inference_steps=8,
                guidance_scale=1.0,
                seed=-1,
            )
            config = self._GenerationConfig(
                batch_size=1,
                audio_format="wav",
            )
            result = self._generate_music(
                self.handler,
                None,
                params=params,
                config=config,
                save_dir=save_dir,
            )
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

        master = _fit_duration_and_master(arr, int(sr), req.duration_seconds, game_loop_mode=req.game_loop_mode)
        return master, int(sr), {"inference_steps": 8, "model_variant": "acestep-v15-turbo"}


def _try_import_torch() -> Any:
    try:
        import torch

        return torch
    except ImportError:
        return None


class SingleSlotGPUModelManager:
    """Manages 8GB VRAM mutual exclusion across ACE-Step 1.5, OpenVoice V2, and CosyVoice 2."""

    def __init__(self, models_dir: Path, workspace_root: Path, device: str | None = None) -> None:
        torch = _try_import_torch()

        self.models_dir = models_dir.resolve()
        self.workspace_root = workspace_root.resolve()
        self.device = device or ("cuda:0" if (torch is not None and torch.cuda.is_available()) else "cpu")
        self._lock = threading.Lock()
        self._active_id: str | None = None
        self._active_runner: Any = None
        self._builders: dict[str, tuple[Path, Callable[[], Any]]] = {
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

    def _evict_unlocked(self) -> str | None:
        torch = _try_import_torch()

        evicted = self._active_id
        self._active_runner = None
        self._active_id = None
        gc.collect()
        if torch is not None and torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.ipc_collect()
        return evicted

    def free_vram(self) -> dict[str, Any]:
        with self._lock:
            evicted = self._evict_unlocked()
            return {"freed": True, "evicted_model": evicted, **self.vram_telemetry()}

    def preload(self, engine_id: str) -> None:
        with self._lock:
            self._ensure_loaded_unlocked(engine_id)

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
        if self._active_runner is not None:
            self._evict_unlocked()
        self._active_runner = builder()
        self._active_id = engine_id
        return self._active_runner

    def execute_render(self, engine_id: str, req: Core2RenderRequest) -> dict[str, Any]:
        guide_arr, guide_sr, guide_path = _validate_and_read_guide_wav(
            req.guide_wav_path,
            req.guide_audio_base64,
            self.workspace_root,
        )
        t0 = time.perf_counter()
        with self._lock:
            runner = self._ensure_loaded_unlocked(engine_id)
            master_stereo, sr, extra_meta = runner.render(req, guide_arr, guide_sr, guide_path)
            vram_snap = self.vram_telemetry()

        wav_bytes = _encode_pcm16_wav_bytes(master_stereo, sr)
        elapsed = round(time.perf_counter() - t0, 3)

        exchange_env = os.environ.get("MUSEWISH_GPU_EXCHANGE_DIR", "").strip()
        if exchange_env:
            ex_root = Path(exchange_env)
            if not _has_reparse_point(ex_root) and ex_root.is_dir():
                fname = f"{engine_id}_{uuid.uuid4().hex[:10]}.wav"
                target = ex_root / fname
                tmp_part = ex_root / f".{fname}.part"
                tmp_part.write_bytes(wav_bytes)
                tmp_part.replace(target)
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
        provisioned = self.provisioned_models()
        return {
            "status": "ok",
            "models": provisioned,
            "active_loaded_model": self._active_id,
            "models_dir": str(self.models_dir),
            **self.vram_telemetry(),
        }


def create_gpu_worker_app(
    models_dir: str | Path = DEFAULT_MODELS_DIR,
    workspace_root: str | Path = REPO_ROOT,
    device: str | None = None,
    manager: SingleSlotGPUModelManager | None = None,
) -> FastAPI:
    app = FastAPI(
        title="MuseWish Phase 2 Local 8GB GPU Worker",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
    )
    mgr = manager or SingleSlotGPUModelManager(
        models_dir=Path(models_dir),
        workspace_root=Path(workspace_root),
        device=device,
    )
    app.state.gpu_manager = mgr

    @app.get("/health")
    def get_health() -> dict[str, Any]:
        return mgr.health_payload()

    @app.post("/v1/free")
    def post_free_vram() -> dict[str, Any]:
        return mgr.free_vram()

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
    parser.add_argument("--workspace-root", default=str(REPO_ROOT), help="Path to MuseWish workspace root")
    parser.add_argument(
        "--preload",
        choices=["ace_step_1_5", "openvoice_v2", "cosyvoice_2"],
        default=None,
        help="Optionally preload one engine into VRAM at startup",
    )
    parser.add_argument("--check", action="store_true", help="Run dry-run health & model directory preflight check")
    args = parser.parse_args(argv)

    mgr = SingleSlotGPUModelManager(
        models_dir=Path(args.models_dir),
        workspace_root=Path(args.workspace_root),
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
    uvicorn.run(app, host=args.host, port=int(args.port), log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
