"""Offline Demucs v4 separation and BasicPitch ONNX transcription, run inside one worker slot."""

from __future__ import annotations

import hashlib
import io
import math
import pickle
import tempfile
from fractions import Fraction
from pathlib import Path
from typing import Callable

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

from studio_core.safe_fs import safe_read_bytes, safe_write_via_callback_atomic


def _strongest_voices(notes: list[dict]) -> list[dict]:
    """Collapse simultaneous candidates in the vocal stem without arpeggiating harmonics."""
    melody = []
    for note in sorted(notes, key=lambda n: n["start_sec"]):
        if not 36 <= note["pitch"] <= 96 or note["velocity"] < 25:
            continue
        if melody and note["start_sec"] - melody[-1]["start_sec"] < 0.065:
            if note["velocity"] > melody[-1]["velocity"]:
                melody[-1] = note
        else:
            melody.append(note)
    return melody


class AlchemyRunner:
    """Only Demucs lives on the GPU. BasicPitch runs in the same slot on CPU."""

    def __init__(self, models_dir: Path, device: str):
        import torch

        filename = "955717e8-8726e21a.th"
        locations = (models_dir / "Demucs", Path(torch.hub.get_dir()) / "checkpoints")
        folder = next((path for path in locations if (path / filename).is_file()), None)
        if folder is None:
            raise FileNotFoundError(filename)
        from demucs.htdemucs import HTDemucs
        from demucs.states import load_model
        from basic_pitch import FilenameSuffix, build_icassp_2022_model_path
        from basic_pitch.inference import Model

        # Keep serving offline and verify the complete official HTDemucs checkpoint
        # before allowing its model class to be deserialized.
        raw = safe_read_bytes(folder, filename, max_bytes=256 * 1024**2)
        if hashlib.sha256(raw).hexdigest() != "8726e21a993978c7ba086d3872e7608d7d5bfca646ca4aca459ffda844faa8b4":
            raise ValueError("Demucs checkpoint digest mismatch.")
        # Training metadata was written with NumPy 1.x. NumPy 2 renamed
        # multiarray, so register its historical qualified name explicitly.
        from numpy._core.multiarray import scalar
        allowed = [HTDemucs, Fraction, np.dtype, np.dtypes.Float64DType,
                   (scalar, "numpy.core.multiarray.scalar")]
        try:
            with torch.serialization.safe_globals(allowed):
                package = torch.load(io.BytesIO(raw), map_location="cpu", weights_only=True)
        except pickle.UnpicklingError as exc:
            raise ValueError("Unsupported HTDemucs checkpoint format.") from exc
        if package.get("klass") is not HTDemucs:
            raise ValueError("Expected an HTDemucs checkpoint.")
        self.model = load_model(package).eval()
        self.pitch = Model(build_icassp_2022_model_path(FilenameSuffix.onnx))
        self.device = device

    def separate(self, stereo: np.ndarray, sr: int, checkpoint: Callable) -> dict:
        import torch
        from demucs.apply import apply_model

        rate = self.model.samplerate
        common = math.gcd(sr, rate)
        mix = resample_poly(stereo, rate // common, sr // common, axis=0)
        tensor = torch.from_numpy(np.ascontiguousarray(mix.T, dtype=np.float32))
        ref = tensor.mean(0)
        mean, scale = ref.mean(), ref.std().clamp_min(1e-6)
        # Demucs invokes this hook at each split, including long reference files.
        hook = self.model.register_forward_pre_hook(lambda *_: checkpoint())
        try:
            checkpoint(.05, "分离人声与伴奏")
            with torch.inference_mode():
                stems = apply_model(self.model, ((tensor - mean) / scale)[None], device=self.device,
                                    split=True, shifts=0, overlap=.25, num_workers=0)[0]
                stems = (stems * scale + mean).cpu().numpy()
        finally:
            hook.remove()

        return {name: np.ascontiguousarray(stem.T) for name, stem in zip(self.model.sources, stems)}

    def transcribe(self, stereo: np.ndarray, sr: int, checkpoint: Callable) -> dict:
        from basic_pitch.inference import predict
        rate = self.model.samplerate
        stems = self.separate(stereo, sr, checkpoint)
        tracks = {}
        with tempfile.TemporaryDirectory(prefix="mw_pitch_") as folder:
            for lane, name in enumerate(("vocals", "other", "bass")):
                checkpoint(.4 + lane * .19, f"转谱 {lane + 1}/3")
                signal = stems[name].mean(axis=1)
                notes = []
                if np.max(np.abs(signal)) > 1e-4:
                    path = safe_write_via_callback_atomic(
                        folder, f"{name}.wav",
                        lambda stream: sf.write(stream, signal, rate, format="WAV", subtype="FLOAT"),
                    )
                    _, _, events = predict(path, model_or_model_path=self.pitch, minimum_note_length=90)
                    for start, end, pitch, strength, _ in events:
                        if end > start >= 0 and 0 <= pitch <= 127 and np.isfinite(strength):
                            notes.append({"start_sec": round(float(start), 4), "end_sec": round(float(end), 4),
                                          "pitch": int(pitch), "velocity": round(float(np.clip(strength * 127, 1, 127)))})
                tracks[name] = sorted(notes, key=lambda n: (n["start_sec"], n["pitch"]))[:4096]
        melody = _strongest_voices(tracks["vocals"])
        intervals = [b["pitch"] - a["pitch"] for a, b in zip(melody, melody[1:])]
        return {"degraded": False, "engine": "demucs_v4_basic_pitch_onnx", "tracks": tracks,
                "notes": melody, "reference_melody_intervals": intervals, "evaluated": len(intervals) >= 5}
