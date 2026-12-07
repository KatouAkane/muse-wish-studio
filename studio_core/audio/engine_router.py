"""3-Core Audio Engine Router (Core 1 White-Box + Core 2 Local 8GB GPU REST + Core 3 BYOK Slots).

Commercial Clean-Room Compliance:
- Core 1 (`symbolic_whitebox`): 100% MIT built-in DSP + trilingual guide vocal, 0 VRAM, instant ready.
- Core 2 (`local_gpu_8gb`): Decoupled HTTP REST adapters for green-listed commercial models ONLY:
    * `ACE-Step 1.5` (`MIT`)
    * `OpenVoice V2` (`MIT`)
    * `CosyVoice 2` (`Apache-2.0`)
- Core 3 (`cloud_byok_slot`): Pure abstract interface slots (`Lyria` / `MiniMax` / `Remote GPU`).
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import shutil
import struct
import urllib.error
import urllib.request
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from ..models import WishBlueprint
from ..providers import UnconfiguredExternalSlot
from ..safe_fs import (
    _normalize_rel_parts,
    directory_session,
    open_session_file,
    replace_session_entry,
    safe_read_bytes,
    write_session_file,
)
from .alchemy_ingestor import probe_phase2_alchemy_tools
from .offline_synth import DEFAULT_SAMPLE_RATE, render_blueprint_to_files

MAX_GPU_AUDIO_BYTES = 80 * 1024 * 1024  # 80 MiB hard cap on GPU worker responses
DEFAULT_GPU_RENDER_TIMEOUT_SEC = float(os.environ.get("MUSEWISH_GPU_RENDER_TIMEOUT_SEC", "240.0"))


def _read_bounded_response(resp: Any, max_bytes: int = MAX_GPU_AUDIO_BYTES) -> bytes:
    """Reads an HTTP response body with a strict upper byte limit."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = resp.read(65536)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise RuntimeError(f"Local GPU worker response exceeded maximum allowed size ({max_bytes} bytes).")
        chunks.append(chunk)
    return b"".join(chunks)


def _parse_wav_container_header(raw_bytes: bytes, label: str) -> dict[str, int]:
    """Strictly validates RIFF/WAVE declared container size, fmt chunk, and data chunk byte completeness."""
    file_size = len(raw_bytes)
    if file_size < 44 or raw_bytes[0:4] != b"RIFF" or raw_bytes[8:12] != b"WAVE":
        raise ValueError(f"File '{label}' is not a valid RIFF/WAVE container.")

    riff_size = struct.unpack_from("<I", raw_bytes, 4)[0]
    if riff_size < 36:
        raise ValueError(f"Invalid RIFF chunk size ({riff_size}) in '{label}'.")
    declared_riff_end = 8 + riff_size
    if file_size < declared_riff_end:
        raise ValueError(
            f"Truncated WAV '{label}': file has {file_size} bytes but RIFF header declares {declared_riff_end} bytes."
        )

    offset = 12
    fmt_info: dict[str, int] | None = None
    data_chunk_size: int | None = None

    while offset + 8 <= declared_riff_end:
        chunk_id = raw_bytes[offset : offset + 4]
        chunk_size = struct.unpack_from("<I", raw_bytes, offset + 4)[0]
        body_start = offset + 8
        body_end = body_start + chunk_size
        if body_end > file_size:
            raise ValueError(
                f"Truncated WAV chunk '{chunk_id.decode('latin1', errors='replace')}' in '{label}': "
                f"declared {chunk_size} bytes, available {max(0, file_size - body_start)} bytes."
            )
        if chunk_id == b"fmt ":
            if chunk_size < 16:
                raise ValueError(f"Invalid WAV fmt chunk size ({chunk_size}) in '{label}'.")
            audio_format, channels, sample_rate, byte_rate, block_align, bits_per_sample = struct.unpack_from(
                "<HHIIHH", raw_bytes, body_start
            )
            fmt_info = {
                "audio_format": int(audio_format),
                "channels": int(channels),
                "sample_rate": int(sample_rate),
                "byte_rate": int(byte_rate),
                "block_align": int(block_align),
                "bits_per_sample": int(bits_per_sample),
            }
        elif chunk_id == b"data":
            data_chunk_size = int(chunk_size)
        offset = body_end + (chunk_size % 2)

    if fmt_info is None or data_chunk_size is None:
        raise ValueError(f"WAV '{label}' missing mandatory 'fmt ' or 'data' chunk.")
    if fmt_info["block_align"] <= 0 or data_chunk_size <= 0:
        raise ValueError(f"WAV '{label}' has invalid block_align or empty data chunk.")

    declared_frames: int | None = None
    if fmt_info["audio_format"] in (1, 3, 0xFFFE):
        if data_chunk_size % fmt_info["block_align"] != 0:
            raise ValueError(
                f"WAV '{label}' data chunk ({data_chunk_size} bytes) is not aligned to block_align ({fmt_info['block_align']})."
            )
        declared_frames = data_chunk_size // fmt_info["block_align"]

    return {
        **fmt_info,
        "data_chunk_size": data_chunk_size,
        "declared_frames": int(declared_frames) if declared_frames is not None else -1,
    }


def validate_wav_file(
    wav_path: Path,
    *,
    expected_duration_sec: float | None = None,
    game_loop_mode: bool = False,
) -> dict[str, Any]:
    """Strictly validates WAV container completeness, declared vs decoded frames, finiteness, and target song duration."""
    raw_bytes = safe_read_bytes(wav_path.parent, wav_path.name, max_bytes=MAX_GPU_AUDIO_BYTES)
    return _validate_wav_bytes(raw_bytes, wav_path.name, expected_duration_sec, game_loop_mode)


def _validate_wav_bytes(raw_bytes: bytes, label: str, expected_duration_sec: float | None,
                        game_loop_mode: bool) -> dict[str, Any]:
    hdr_meta = _parse_wav_container_header(raw_bytes, label)

    try:
        info = sf.info(io.BytesIO(raw_bytes))
        arr, sr = sf.read(io.BytesIO(raw_bytes), always_2d=True)
    except Exception as exc:
        raise ValueError(f"Failed to decode WAV '{label}': {exc}") from exc

    frames, channels = int(arr.shape[0]), int(arr.shape[1]) if arr.ndim == 2 else (0, 0)
    declared_frames = hdr_meta["declared_frames"]
    if declared_frames > 0 and frames != declared_frames:
        raise ValueError(
            f"Truncated or corrupt WAV '{label}': header declared {declared_frames} frames, decoded {frames}."
        )
    if int(info.frames) != frames:
        raise ValueError(
            f"WAV '{label}' frame mismatch: container metadata={info.frames}, decoded={frames}."
        )
    if frames < 64:
        raise ValueError(f"Decoded WAV '{label}' has too few frames ({frames}).")
    if channels not in (1, 2) or channels != hdr_meta["channels"]:
        raise ValueError(f"Decoded WAV '{label}' has unsupported or mismatched channel count ({channels}).")
    if not (8000 <= int(sr) <= 192000) or int(sr) != hdr_meta["sample_rate"]:
        raise ValueError(f"Decoded WAV '{label}' has out-of-range or mismatched sample rate ({sr} Hz).")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"Decoded WAV '{label}' contains non-finite NaN/Inf samples.")
    peak = float(np.max(np.abs(arr)))
    if peak <= 1e-6:
        raise ValueError(f"Decoded WAV '{label}' is silent (peak={peak:.2e}).")

    duration_sec = frames / float(sr)
    if expected_duration_sec is not None and float(expected_duration_sec) > 0.0:
        target = float(expected_duration_sec)
        if game_loop_mode:
            tol = max(0.5, target * 0.05)
            min_dur = max(0.5, target - tol)
            max_dur = target + tol
        else:
            min_dur = max(0.5, target * 0.85)
            max_dur = max(target * 1.25, target + 4.0)
        if duration_sec < min_dur or duration_sec > max_dur:
            raise ValueError(
                f"Decoded WAV '{label}' duration {duration_sec:.2f}s mismatches target task duration "
                f"{target:.2f}s (allowed [{min_dur:.2f}s, {max_dur:.2f}s])."
            )

    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    return {
        "sample_rate": int(sr),
        "frames": frames,
        "declared_frames": declared_frames if declared_frames > 0 else frames,
        "channels": channels,
        "duration_sec": round(duration_sec, 4),
        "peak_linear": round(peak, 6),
        "sha256": sha256,
    }


@dataclass(frozen=True)
class GreenCommercialEngineSpec:
    engine_id: str
    display_name: str
    core_tier: str                 # core1_whitebox | core2_local_gpu | core3_cloud_slot
    license: str                   # MIT | Apache-2.0 | Interface-Only
    min_vram_gb: float
    endpoint_path: str
    description: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


GREEN_ENGINE_CATALOG: dict[str, GreenCommercialEngineSpec] = {
    "symbolic_whitebox": GreenCommercialEngineSpec(
        engine_id="symbolic_whitebox",
        display_name="Core 1 · 白盒物理波表混音与三语导唱核",
        core_tier="core1_whitebox",
        license="MIT",
        min_vram_gb=0.0,
        endpoint_path="in_process",
        description="零显存秒级出声，支持五轨分轨混音、三段Biquad EQ、底鼓侧链闪避、三语导唱与游戏无缝循环。",
    ),
    "ace_step_1_5": GreenCommercialEngineSpec(
        engine_id="ace_step_1_5",
        display_name="Core 2 · ACE-Step 1.5 全曲声学大模型",
        core_tier="core2_local_gpu",
        license="MIT",
        min_vram_gb=6.0,
        endpoint_path="/v1/ace-step/generate",
        description="商用友好 MIT 协议本机 8GB 显卡全曲生成适配器（进程隔离 REST 调用）。",
    ),
    "openvoice_v2": GreenCommercialEngineSpec(
        engine_id="openvoice_v2",
        display_name="Core 2 · OpenVoice V2 音色克隆精染核",
        core_tier="core2_local_gpu",
        license="MIT",
        min_vram_gb=4.0,
        endpoint_path="/v1/openvoice/convert",
        description="MIT 协议零样本跨语种音色转换适配器，将白盒导唱升级为真实歌手音色。",
    ),
    "cosyvoice_2": GreenCommercialEngineSpec(
        engine_id="cosyvoice_2",
        display_name="Core 2 · CosyVoice 2 多语表现力声学核",
        core_tier="core2_local_gpu",
        license="Apache-2.0",
        min_vram_gb=6.0,
        endpoint_path="/v1/cosyvoice/synthesize",
        description="Apache-2.0 协议中日英细腻呼吸感声线合成适配器。",
    ),
}


class LocalGPUModelAdapter:
    """Zero-proxy loopback HTTP REST client for decoupled Phase 2 local 8GB GPU worker."""

    def __init__(
        self,
        base_url: str | None = None,
        exchange_dir: str | Path | None = None,
        max_audio_bytes: int = MAX_GPU_AUDIO_BYTES,
    ) -> None:
        raw_url = base_url or os.environ.get("MUSEWISH_LOCAL_GPU_URL", "http://127.0.0.1:8019")
        self.base_url = raw_url.rstrip("/")
        env_exchange = exchange_dir or os.environ.get("MUSEWISH_GPU_EXCHANGE_DIR")
        # Preserve raw unresolved configured path so symlinks/junctions on exchange_dir itself are caught!
        self._raw_exchange_dir: Path | None = Path(env_exchange) if env_exchange else None
        self.exchange_dir: Path | None = self._raw_exchange_dir
        self.max_audio_bytes = max(1024 * 1024, int(max_audio_bytes))
        self._exchange_ancestry = None
        if self._raw_exchange_dir is not None:
            try:
                with directory_session(self._raw_exchange_dir) as root:
                    self._exchange_ancestry = root.ancestry
            except (OSError, ValueError):
                pass
        # Bypass environment proxies so localhost checks never stall or route externally
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    @contextmanager
    def _exchange_root(self):
        if self._raw_exchange_dir is None or self._exchange_ancestry is None:
            raise RuntimeError(
                "Local GPU worker file-exchange protocol is disabled (no verified exchange_dir)."
            )
        try:
            with directory_session(self._raw_exchange_dir) as root:
                if root.ancestry != self._exchange_ancestry:
                    raise ValueError("Configured GPU exchange directory identity changed")
                yield root
        except (OSError, ValueError) as exc:
            raise RuntimeError(f"Unsafe or unavailable GPU exchange_dir: {exc}") from exc

    def _register_exchange_directories(self) -> dict:
        registered = {}
        try:
            with self._exchange_root() as root:
                pending = [()]
                while pending:
                    path = pending.pop()
                    with root.directory(path) as folder:
                        registered[tuple(os.path.normcase(p) for p in path)] = folder.ancestry
                        for name in folder.names():
                            try:
                                with folder.directory((name,)):
                                    pending.append((*path, name))
                            except (OSError, ValueError):
                                continue
        except RuntimeError:
            return {}
        return registered

    @contextmanager
    def _open_exchange_file(self, rel_name: str, registered: dict | None):
        try:
            parts = _normalize_rel_parts(str(rel_name or "").strip())
            with self._exchange_root() as root, root.directory(parts[:-1]) as parent:
                if registered is not None:
                    expected = registered.get(tuple(os.path.normcase(p) for p in parts[:-1]))
                    if expected != parent.ancestry:
                        raise ValueError("GPU exchange parent is unregistered or has changed")
                with open_session_file(parent, parts[-1], max_bytes=self.max_audio_bytes) as stream:
                    yield stream
        except (OSError, ValueError) as exc:
            raise RuntimeError(f"GPU exchange file rejected: {exc}") from exc

    def _resolve_exchange_file(self, rel_name: str) -> Path:
        """Verify a legacy caller's exchange filename without using it for a production read."""
        with self._open_exchange_file(rel_name, None):
            return self._raw_exchange_dir.joinpath(*_normalize_rel_parts(rel_name.strip()))

    def _read_exchange_file_bytes(self, rel_name: str, registered: dict | None = None) -> bytes:
        with self._open_exchange_file(rel_name, registered) as stream:
            raw = stream.read(self.max_audio_bytes + 1)
            if len(raw) > self.max_audio_bytes:
                raise RuntimeError("GPU exchange file exceeds maximum allowed audio byte limit")
            return raw

    def probe_health(self, timeout_sec: float = 0.35) -> dict[str, Any]:
        url = f"{self.base_url}/health"
        req = urllib.request.Request(url, headers={"Connection": "close"}, method="GET")
        try:
            with self._opener.open(req, timeout=timeout_sec) as resp:
                body = json.loads(_read_bounded_response(resp, max_bytes=1024 * 1024).decode("utf-8"))
                return {
                    "online": resp.status == 200,
                    "base_url": self.base_url,
                    "loaded_models": body.get("models", []),
                    "vram_free_gb": body.get("vram_free_gb"),
                }
        except Exception as exc:
            return {
                "online": False,
                "base_url": self.base_url,
                "loaded_models": [],
                "reason": f"worker_offline ({type(exc).__name__})",
            }

    def invoke_render(
        self,
        engine_spec: GreenCommercialEngineSpec,
        payload: dict[str, Any],
        output_wav_path: Path,
        timeout_sec: float = DEFAULT_GPU_RENDER_TIMEOUT_SEC,
        *,
        expected_duration_sec: float | None = None,
        game_loop_mode: bool = False,
        output_session=None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{engine_spec.endpoint_path}"
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=encoded,
            headers={"Content-Type": "application/json", "Connection": "close"},
            method="POST",
        )
        registered = self._register_exchange_directories()
        with self._opener.open(req, timeout=timeout_sec) as resp:
            content_type = (resp.headers.get("Content-Type") or "").lower()
            raw_bytes = _read_bounded_response(resp, max_bytes=self.max_audio_bytes)
            worker_meta: dict[str, Any] = {}

            if "audio/" in content_type or raw_bytes[:4] == b"RIFF":
                wav_bytes = raw_bytes
            else:
                parsed = json.loads(raw_bytes.decode("utf-8"))
                if not isinstance(parsed, dict):
                    raise RuntimeError("Local GPU worker JSON response must be an object.")
                if "audio_base64" in parsed:
                    wav_bytes = base64.b64decode(parsed["audio_base64"], validate=True)
                    if len(wav_bytes) > self.max_audio_bytes:
                        raise RuntimeError("Decoded audio_base64 exceeds maximum allowed byte limit.")
                elif "exchange_file" in parsed:
                    wav_bytes = self._read_exchange_file_bytes(str(parsed["exchange_file"]), registered)
                elif "wav_path" in parsed:
                    raise RuntimeError(
                        "Arbitrary local 'wav_path' protocol is disabled for security; "
                        "return bounded audio stream, audio_base64, or a relative 'exchange_file' inside exchange_dir."
                    )
                else:
                    raise RuntimeError("Local GPU worker response did not contain valid WAV audio or audio_base64.")
                worker_meta = {k: v for k, v in parsed.items() if k not in ("audio_base64", "wav_path")}

            audio_info = _validate_wav_bytes(wav_bytes, output_wav_path.name, expected_duration_sec, game_loop_mode)
            if output_session is None:
                with directory_session(output_wav_path.parent, create=True) as root:
                    write_session_file(root, output_wav_path.name, lambda fh: fh.write(wav_bytes))
            else:
                write_session_file(output_session, output_wav_path.name, lambda fh: fh.write(wav_bytes))
            return {
                "engine": engine_spec.engine_id,
                "master_wav": str(output_wav_path),
                "audio_info": audio_info,
                "worker_meta": worker_meta,
            }


class AudioEngineRouter:
    """Unified 3-Core dispatcher bridging White-Box DSP, Local 8GB GPU Models, and Cloud Interface Slots."""

    def __init__(
        self,
        local_gpu_url: str | None = None,
        workspace_root: str | Path | None = None,
        gpu_exchange_dir: str | Path | None = None,
    ) -> None:
        self.gpu_adapter = LocalGPUModelAdapter(base_url=local_gpu_url, exchange_dir=gpu_exchange_dir)
        self.workspace_root = Path(workspace_root) if workspace_root else Path(__file__).resolve().parent.parent.parent
        self.cloud_slots: dict[str, UnconfiguredExternalSlot] = {
            "lyria_3_5_slot": UnconfiguredExternalSlot(
                "lyria_3_5_slot",
                "Interface slot reserved for Google Lyria 3.5 / Lyria RealTime BYOK integration.",
            ),
            "minimax_music_slot": UnconfiguredExternalSlot(
                "minimax_music_slot",
                "Interface slot reserved for MiniMax Music API commercial BYOK integration.",
            ),
            "remote_gpu_render_slot": UnconfiguredExternalSlot(
                "remote_gpu_render_slot",
                "Interface slot reserved for remote Colab / Serverless GPU render worker.",
            ),
        }

    def get_engines_status(self, probe_timeout_sec: float = 0.30) -> dict[str, Any]:
        gpu_health = self.gpu_adapter.probe_health(timeout_sec=probe_timeout_sec)
        alchemy_probe = probe_phase2_alchemy_tools(self.workspace_root)
        loaded = set(gpu_health.get("loaded_models", []))

        engines: dict[str, dict[str, Any]] = {}
        for eid, spec in GREEN_ENGINE_CATALOG.items():
            if spec.core_tier == "core1_whitebox":
                ready = True
                status_label = "ready_builtin"
            else:
                ready = bool(gpu_health["online"] and (not loaded or eid in loaded))
                status_label = "ready_local_gpu" if ready else "standby_phase2_worker_offline"
            engines[eid] = {
                **spec.to_dict(),
                "ready": ready,
                "status": status_label,
            }

        return {
            "active_default": "symbolic_whitebox",
            "core1_whitebox_ready": True,
            "core2_local_gpu_worker": gpu_health,
            "phase2_alchemy_probes": alchemy_probe,
            "engines": engines,
            "core3_cloud_slots": {k: slot.worker_status() for k, slot in self.cloud_slots.items()},
        }

    def build_core2_generation_payload(
        self,
        blueprint: WishBlueprint,
        guide_wav_path: str | None = None,
    ) -> dict[str, Any]:
        """Formats timestamped lyrics, BPM/Key tags, and white-box guide stem path for ACE-Step / CosyVoice 2."""
        sec_per_beat = 60.0 / max(48, blueprint.bpm)
        beats_per_bar = int(blueprint.time_sig.split("/")[0]) if "/" in blueprint.time_sig else 4
        lrc_lines: list[str] = []
        cursor_beat = 0.0
        for sec in blueprint.sections:
            sec_t = cursor_beat * sec_per_beat
            mm, ss = int(sec_t // 60), sec_t % 60.0
            lrc_lines.append(f"[{mm:02d}:{ss:05.2f}][{sec.kind}]")
            if sec.lyrics_lines:
                line_step = (sec.bars * beats_per_bar) / max(1, len(sec.lyrics_lines))
                for idx, ln in enumerate(sec.lyrics_lines):
                    lt = (cursor_beat + idx * line_step) * sec_per_beat
                    lmm, lss = int(lt // 60), lt % 60.0
                    lrc_lines.append(f"[{lmm:02d}:{lss:05.2f}]{ln}")
            cursor_beat += sec.bars * beats_per_bar

        return {
            "title": blueprint.title,
            "prompt_tags": blueprint.prompt_tags_export,
            "bpm": blueprint.bpm,
            "key_root": blueprint.key_root,
            "scale_mode": blueprint.scale_mode,
            "duration_seconds": blueprint.duration_seconds(),
            "language_mode": blueprint.language_mode,
            "vocal_gender": blueprint.vocal_gender,
            "game_loop_mode": blueprint.game_loop_mode,
            "timestamped_lyrics": "\n".join(lrc_lines),
            "guide_wav_path": guide_wav_path or "",
        }

    def render_project_audio(
        self,
        blueprint: WishBlueprint,
        output_dir: str | Path,
        engine_mode: str = "symbolic_whitebox",
        sample_rate: int = DEFAULT_SAMPLE_RATE,
        prefer_edge_tts: bool = False,
        fallback_to_whitebox: bool = True,
    ) -> dict[str, Any]:
        """Renders audio through the requested engine tier, ensuring white-box stems are always available."""
        out_root = Path(os.path.abspath(output_dir))
        with directory_session(out_root, create=True) as output:
            if engine_mode in self.cloud_slots:
                if not fallback_to_whitebox:
                    raise RuntimeError(f"Cloud slot '{engine_mode}' is interface-only and not enabled.")
                wb = render_blueprint_to_files(
                    blueprint=blueprint,
                    output_dir=out_root,
                    sample_rate=sample_rate,
                    prefer_edge_tts=prefer_edge_tts,
                )
                wb["requested_engine"] = engine_mode
                wb["degraded_to_whitebox"] = True
                wb["degrade_reason"] = f"Cloud slot '{engine_mode}' is interface-only."
                return wb

            # Always render white-box stems first so the 5-track DAW mixer and guide reference stay populated
            wb_result = render_blueprint_to_files(
                blueprint=blueprint,
                output_dir=out_root,
                sample_rate=sample_rate,
                prefer_edge_tts=prefer_edge_tts,
            )

            if engine_mode == "symbolic_whitebox" or engine_mode not in GREEN_ENGINE_CATALOG:
                wb_result["requested_engine"] = engine_mode
                wb_result["degraded_to_whitebox"] = False
                return wb_result

            # Core 2 Local GPU Model dispatch (`ace_step_1_5`, `openvoice_v2`, `cosyvoice_2`)
            spec = GREEN_ENGINE_CATALOG[engine_mode]
            health = self.gpu_adapter.probe_health(timeout_sec=0.25)
            if not health["online"]:
                if not fallback_to_whitebox:
                    raise RuntimeError(f"Local GPU engine '{engine_mode}' unavailable: {health.get('reason')}")
                return {
                    **wb_result,
                    "requested_engine": engine_mode,
                    "degraded_to_whitebox": True,
                    "degrade_reason": f"Local GPU worker offline ({health.get('reason')}); rendered via Core 1 white-box DSP.",
                }

            payload = self.build_core2_generation_payload(
                blueprint=blueprint,
                guide_wav_path=wb_result["stem_wavs"].get("vocal") if engine_mode in ("openvoice_v2", "cosyvoice_2") else wb_result["master_wav"],
            )
            wb_backup = out_root / "master_whitebox.wav"
            gpu_stage = out_root / f".gpu_stage_{engine_mode}_{uuid.uuid4().hex[:8]}.wav"
            target_duration_sec = blueprint.duration_seconds()
            try:
                backed_up = False
                try:
                    gpu_res = self.gpu_adapter.invoke_render(
                        spec,
                        payload,
                        gpu_stage,
                        expected_duration_sec=target_duration_sec,
                        game_loop_mode=bool(blueprint.game_loop_mode),
                        output_session=output,
                    )
                    audio_info = gpu_res["audio_info"]
                    with open_session_file(output, "master.wav", max_bytes=MAX_GPU_AUDIO_BYTES) as original:
                        write_session_file(output, wb_backup.name, lambda dest: shutil.copyfileobj(original, dest))
                    backed_up = True
                    replace_session_entry(output, gpu_stage.name, "master.wav")
                except BaseException:
                    if backed_up:
                        try:
                            output.remove(wb_backup.name)
                        except (OSError, ValueError):
                            pass
                    raise
                finally:
                    try:
                        output.remove(gpu_stage.name)
                    except (OSError, ValueError):
                        pass
                return {
                    **wb_result,
                    "engine": engine_mode,
                    "requested_engine": engine_mode,
                    "sample_rate": int(audio_info["sample_rate"]),
                    "duration_sec": float(audio_info["duration_sec"]),
                    "degraded_to_whitebox": False,
                    "whitebox_reference_wav": str(wb_backup),
                    "audio_info": audio_info,
                    "worker_meta": gpu_res.get("worker_meta", {}),
                }
            except (urllib.error.URLError, TimeoutError, OSError, RuntimeError, ValueError) as exc:
                if not fallback_to_whitebox:
                    raise RuntimeError(f"Local GPU engine '{engine_mode}' unavailable: {exc}") from exc
                return {
                    **wb_result,
                    "engine": "symbolic_whitebox",
                    "requested_engine": engine_mode,
                    "degraded_to_whitebox": True,
                    "degrade_reason": f"Local GPU worker failed ({type(exc).__name__}: {exc}); preserved verified Core 1 white-box master.",
                }
