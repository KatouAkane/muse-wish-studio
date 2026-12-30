"""Budgeted voice, humming, style uploads, and persona browsing."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Literal
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.routing import APIRoute
from studio_core.audio import DEFAULT_SAMPLE_RATE, AudioEngineRouter, hum_to_blueprint
from studio_core.models import SongProject, StyleDNA, WishBlueprint
from studio_core.pack_loader import PackRegistry
from studio_core.safe_fs import safe_read_bytes
from studio_core.style_learner import (
    aggregate_artist_persona,
    extract_style_dna_from_midi,
    extract_style_dna_from_wav,
)
from .project_store import ProjectStore
from ._api_helpers import (
    MAX_HUM_UPLOAD_BYTES,
    MAX_STYLE_FILE_BYTES,
    MAX_STYLE_TOTAL_BYTES,
    MAX_STYLE_FILE_COUNT,
    _project_view_payload,
    _save_project_checked,
    _upload_staging_directory,
)




def register_ingestion_routes(
    router: APIRouter, store: ProjectStore, pack_reg: PackRegistry,
    audio_router: AudioEngineRouter, dsp_thread_sem: threading.Semaphore,
    get_executor: Callable[[], ThreadPoolExecutor], budgeted_upload_route: type[APIRoute],
    _stream_upload_to_file: Callable[..., Awaitable[int]],
    _render_and_attach: Callable[..., tuple[dict[str, Any], dict[str, Any], SongProject]],
) -> APIRouter:
    # ------------------------------------------------------------------
    # Hum-to-Song Audio Alchemy & Reference Style DNA Learning
    # ------------------------------------------------------------------

    uploads = APIRouter(route_class=budgeted_upload_route)

    @uploads.post("/api/voices")
    async def extract_voice(file: UploadFile = File(...), name: str = Form(..., min_length=1, max_length=80)):
        if Path(file.filename or "").suffix.lower() != ".wav" or not name.strip():
            raise HTTPException(400, "请提供音色卡名称与 5 至 15 秒自有授权 WAV 干声")
        with _upload_staging_directory("mw_voice_") as tmp_dir:
            wav = tmp_dir / "voice.wav"
            if not await _stream_upload_to_file(file, wav, max_file_bytes=MAX_HUM_UPLOAD_BYTES):
                raise HTTPException(400, "干声文件为空")

            def _extract():
                with dsp_thread_sem:
                    return audio_router.gpu_adapter.extract_voice(wav, name.strip())

            try:
                return await asyncio.get_running_loop().run_in_executor(get_executor(), _extract)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
            except (RuntimeError, OSError) as exc:
                raise HTTPException(503, str(exc)) from exc

    @uploads.post("/api/hum-to-song")
    async def hum_to_song(
        file: UploadFile = File(...),
        wish_text: str = Form("根据哼唱动机编配温暖律动编曲"),
        genre_pack_id: str | None = Form(None),
        language_mode: str = Form("zh"),
        vocal_gender: str = Form("female"),
        time_sig: Literal["4/4", "3/4", "6/8"] = Form("4/4"),
        auto_render: bool = Form(False),
        sample_rate: int = Form(DEFAULT_SAMPLE_RATE),
    ) -> dict[str, Any]:
        suffix = Path(file.filename or "hum.wav").suffix.lower() or ".wav"
        if suffix not in (".wav", ".flac", ".ogg", ".aif", ".aiff"):
            raise HTTPException(status_code=400, detail=f"Unsupported hum audio format '{suffix}'.")

        with _upload_staging_directory("mw_hum_") as tmp_dir:
            tmp_wav = tmp_dir / f"hum_input{suffix}"
            written_bytes = await _stream_upload_to_file(
                file,
                tmp_wav,
                max_file_bytes=MAX_HUM_UPLOAD_BYTES,
            )
            if written_bytes == 0:
                raise HTTPException(status_code=400, detail="Uploaded hum audio file is empty.")

            def _analyze_hum_blocking() -> tuple[WishBlueprint, dict[str, Any]]:
                with dsp_thread_sem:
                    return hum_to_blueprint(
                        hum_wav_or_audio=tmp_wav,
                        time_sig=time_sig,
                        transcribe=audio_router.gpu_adapter.separate_and_transcribe,
                        wish_text=wish_text,
                        genre_pack_id=genre_pack_id or None,
                        language_mode=language_mode,
                        vocal_gender=vocal_gender,
                        packs_dir=str(pack_reg.packs_dir),
                    )

            loop = asyncio.get_running_loop()
            try:
                bp, motif = await loop.run_in_executor(get_executor(), _analyze_hum_blocking)
            except Exception as exc:
                raise HTTPException(
                    status_code=400,
                    detail=f"Failed to analyze hum audio (expected readable WAV): {exc}",
                ) from exc

            proj = store.create_project(blueprint=bp, variants={"A": bp}, active_variant="A")
            saved_hum = store.write_upload_bytes(
                proj.project_id, f"hum_input{suffix}", safe_read_bytes(tmp_dir, tmp_wav.name, max_bytes=MAX_HUM_UPLOAD_BYTES),
                expected_directory=proj._directory_identity,
            )
            proj.artifacts["hum_source"] = f"uploads/{saved_hum.name}"
            _save_project_checked(store, proj)

            render_res: dict[str, Any] | None = None
            if auto_render:
                def _render_hum_blocking() -> tuple[dict[str, Any], dict[str, Any], SongProject]:
                    with dsp_thread_sem:
                        return _render_and_attach(
                            store=store,
                            audio_router=audio_router,
                            project=proj,
                            engine_mode="symbolic_whitebox",
                            sample_rate=sample_rate,
                            prefer_edge_tts=False,
                            fallback_to_whitebox=True,
                            run_qa=True,
                        )

                render_res, _, proj = await loop.run_in_executor(get_executor(), _render_hum_blocking)

            proj_dict, urls, rel_status = _project_view_payload(store, proj)
            return {
                "project_id": proj.project_id,
                "motif": motif,
                "project": proj_dict,
                "artifact_urls": urls,
                "release_status": rel_status,
                "render_result": render_res,
            }

    @uploads.post("/api/style/learn")
    async def learn_style_dna(
        files: list[UploadFile] | None = File(default=None),
        file: UploadFile | None = File(default=None),
        persona_name: str | None = Form(default=None),
    ) -> dict[str, Any]:
        incoming: list[UploadFile] = []
        if files:
            incoming.extend(files)
        if file is not None:
            incoming.append(file)
        if not incoming:
            raise HTTPException(status_code=400, detail="Upload at least one `.wav` or `.mid` reference file.")
        if len(incoming) > MAX_STYLE_FILE_COUNT:
            raise HTTPException(
                status_code=400,
                detail=f"Too many reference files ({len(incoming)}); maximum allowed is {MAX_STYLE_FILE_COUNT}.",
            )

        with _upload_staging_directory("mw_style_") as tmp_dir:
            staged_files: list[tuple[str, str, Path]] = []
            total_req_bytes = 0
            for idx, up in enumerate(incoming):
                fname = Path(up.filename or f"ref_{idx}.wav").name
                ext = Path(fname).suffix.lower()
                if ext not in (".mid", ".midi", ".wav", ".flac", ".ogg", ".aif", ".aiff"):
                    raise HTTPException(
                        status_code=400,
                        detail=f"Unsupported reference format '{ext}' for '{fname}'. Use .wav or .mid.",
                    )
                dest = tmp_dir / f"{idx}_{fname}"
                remaining = MAX_STYLE_TOTAL_BYTES - total_req_bytes
                written = await _stream_upload_to_file(
                    up,
                    dest,
                    max_file_bytes=MAX_STYLE_FILE_BYTES,
                    request_remaining_bytes=remaining,
                )
                total_req_bytes += written
                if written == 0:
                    continue
                staged_files.append((fname, ext, dest))

            if not staged_files:
                raise HTTPException(status_code=400, detail="No valid non-empty reference files were provided.")

            def _extract_style_blocking() -> list[StyleDNA]:
                with dsp_thread_sem:
                    out_dnas: list[StyleDNA] = []
                    for _, ext, dest in staged_files:
                        if ext in (".mid", ".midi"):
                            out_dnas.append(
                                extract_style_dna_from_midi(
                                    dest,
                                    persona_name=persona_name if len(staged_files) == 1 else None,
                                )
                            )
                        else:
                            out_dnas.append(
                                extract_style_dna_from_wav(
                                    dest,
                                    transcribe=audio_router.gpu_adapter.separate_and_transcribe,
                                    persona_name=persona_name if len(staged_files) == 1 else None,
                                )
                            )
                    return out_dnas

            loop = asyncio.get_running_loop()
            try:
                extracted = await loop.run_in_executor(get_executor(), _extract_style_blocking)
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"Failed to extract StyleDNA: {exc}") from exc

            final_dna = (
                extracted[0]
                if len(extracted) == 1
                else aggregate_artist_persona(extracted, persona_name=persona_name or f"融合风格人格 ({len(extracted)} 首)")
            )
            saved_path = store.save_persona(final_dna)
            return {
                "style_dna": final_dna.to_dict(),
                "source_count": len(extracted),
                "saved_path": str(saved_path),
            }

    @router.get("/api/style/personas")
    def list_personas() -> dict[str, Any]:
        return {"personas": [p.to_dict() for p in store.list_personas()]}

    @router.get("/api/style/personas/{dna_id}")
    def get_persona(dna_id: str) -> dict[str, Any]:
        dna = store.get_persona(dna_id)
        if dna is None:
            raise HTTPException(status_code=404, detail=f"StyleDNA persona '{dna_id}' not found.")
        return {"style_dna": dna.to_dict()}

    # The caller includes this after Phase D and artifacts, before the static mount.
    return uploads
