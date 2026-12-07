"""MuseWish Studio FastAPI Workbench Service (127.0.0.1:8765, 100% MIT Clean-Room).

Exposes the complete white-box AI music workbench API consumed by the M4 Obsidian Aurora Web DAW,
the M5 Antigravity `muse-wish-studio` plugin, and `studio_cli.py`.
"""

from __future__ import annotations

import asyncio
import json
import mimetypes
import os
import re
import tempfile
import threading
import urllib.parse
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.routing import APIRoute
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.formparsers import MultiPartException

from studio_core import __version__ as CORE_VERSION
from studio_core.audio import DEFAULT_SAMPLE_RATE, AudioEngineRouter, hum_to_blueprint
from studio_core.audio_qa_gate import compute_blueprint_hash, evaluate_g4_prosody_and_lyrics, run_audio_qa_gate
from studio_core.export import (
    QAEvaluationError,
    build_render_credential,
    export_project_bundle,
    verify_render_credential,
)
from studio_core.lyric_style_linter import lint_lyrics_lines
from studio_core.model_router import MultiModelRouter
from studio_core.models import (
    SectionSpec,
    SongProject,
    StyleDNA,
    TrackMixSpec,
    WishBlueprint,
)
from studio_core.pack_loader import PackRegistry
from studio_core.prosody_guard import auto_fix_section_prosody, evaluate_and_align_section
from studio_core.providers import PlusCoProducerBridge
from studio_core.safe_fs import (
    directory_session, open_session_file, safe_open_exclusive_write_binary,
    safe_read_bytes,
)
from studio_core.style_learner import (
    aggregate_artist_persona,
    check_melody_originality,
    extract_style_dna_from_midi,
    extract_style_dna_from_wav,
)
from studio_core.wish_composer import (
    apply_local_rewish,
    build_smooth_chord_voicing,
    compose_wish_blueprint,
    generate_wish_variants,
    musepattern_to_notes,
    notes_to_musepattern,
    reroll_single_track,
)

from .project_store import (
    DEFAULT_WORKSPACE_ROOT,
    LockedSectionError,
    ProjectExistsError,
    ProjectStore,
    export_commit_updates,
    render_commit_updates,
    RevisionConflictError,
    evaluate_release_qualification,
    validate_section_locks_invariance,
)

MAX_HUM_UPLOAD_BYTES = 20 * 1024 * 1024       # 20 MiB per hum upload
MAX_STYLE_FILE_BYTES = 25 * 1024 * 1024       # 25 MiB per style reference file
MAX_STYLE_TOTAL_BYTES = 60 * 1024 * 1024      # 60 MiB total across multi-file style upload
MAX_STYLE_FILE_COUNT = 8
MAX_CONCURRENT_DSP_JOBS = 2
MAX_INFLIGHT_UPLOAD_JOBS = 4
MAX_INFLIGHT_UPLOAD_BYTES = 64 * 1024 * 1024  # 64 MiB total concurrent upload queue budget


class UploadBudgetGuard:
    """Accounts for in-flight upload bodies from receipt through analysis."""

    def __init__(self, max_jobs: int = MAX_INFLIGHT_UPLOAD_JOBS, max_bytes: int = MAX_INFLIGHT_UPLOAD_BYTES) -> None:
        self.max_jobs = max(1, int(max_jobs))
        self.max_bytes = max(1024, int(max_bytes))
        self._lock = threading.Lock()
        self._active_jobs = 0
        self._active_bytes = 0

    def try_acquire_job(self) -> bool:
        with self._lock:
            if self._active_jobs >= self.max_jobs:
                return False
            self._active_jobs += 1
            return True

    def release_job(self, reserved_bytes: int) -> None:
        with self._lock:
            self._active_jobs = max(0, self._active_jobs - 1)
            self._active_bytes = max(0, self._active_bytes - max(0, int(reserved_bytes)))

    def try_reserve_bytes(self, delta: int) -> bool:
        inc = max(0, int(delta))
        with self._lock:
            if self._active_bytes + inc > self.max_bytes:
                return False
            self._active_bytes += inc
            return True

    @contextmanager
    def upload_job(self) -> Iterator[Callable[[int], None]]:
        if not self.try_acquire_job():
            raise HTTPException(status_code=503, detail="Too many concurrent upload jobs; retry shortly.")

        reserved_bytes = 0

        def reserve_bytes(count: int) -> None:
            nonlocal reserved_bytes
            if not self.try_reserve_bytes(count):
                raise HTTPException(
                    status_code=503,
                    detail="Concurrent upload queue memory/staging budget reached; retry shortly.",
                )
            reserved_bytes += count

        try:
            yield reserve_bytes
        finally:
            self.release_job(reserved_bytes)

    def snapshot(self) -> dict[str, int]:
        with self._lock:
            return {
                "active_jobs": self._active_jobs,
                "max_jobs": self.max_jobs,
                "active_bytes": self._active_bytes,
                "max_bytes": self.max_bytes,
            }


# ----------------------------------------------------------------------
# Pydantic Request Contracts (Fact-First API Spec for M4 Web DAW & M5 MCP)
# ----------------------------------------------------------------------


class WishRequest(BaseModel):
    wish_text: str = Field(..., min_length=1, max_length=2000, description="Natural-language song wish.")
    genre_pack_id: str | None = Field(default=None, description="Optional `.musepack.json` id; auto-inferred if omitted.")
    language_mode: Literal["zh", "ja", "en", "zh_en", "ja_en"] = Field(default="zh")
    vocal_gender: Literal["female", "male", "instrumental"] = Field(default="female")
    mood_x: float = Field(default=0.62, ge=0.0, le=1.0, description="0=dark/deep .. 1=bright/shimmering")
    mood_y: float = Field(default=0.58, ge=0.0, le=1.0, description="0=calm/intimate .. 1=energetic/driving")
    bpm_override: int | None = Field(default=None, ge=48, le=220)
    key_override: str | None = Field(default=None, max_length=8)
    game_loop_mode: bool = Field(default=False)
    style_dna_id: str | None = Field(default=None, description="Optional saved StyleDNA persona id.")
    generate_variants: bool = Field(default=True, description="Generate A/B/C blind-test variants.")
    auto_render: bool = Field(default=False, description="Immediately render Core 1 audio & run 4-Gate QA.")
    engine_mode: str = Field(default="symbolic_whitebox")
    sample_rate: int = Field(default=DEFAULT_SAMPLE_RATE, ge=8000, le=96000)
    project_id: str | None = Field(default=None, description="Optional custom project_id.")


class LocalRewishRequest(BaseModel):
    target_section_id: str = Field(..., min_length=1)
    rewish_instruction: str = Field(..., min_length=1, max_length=1000)
    new_lyrics_lines: list[str] | None = None
    new_chord_symbols: list[str] | None = None
    energy_delta: float | None = Field(default=None, ge=-0.8, le=0.8)
    expected_revision: int | None = Field(default=None, ge=1)
    repair_source: Literal["manual_edit", "auto_repair"] = Field(default="manual_edit")


class RerollTrackRequest(BaseModel):
    track_name: Literal["drums", "bass", "chords", "vocal", "melody", "arp"]
    section_id: str | None = None
    seed_salt: str | None = None
    expected_revision: int | None = Field(default=None, ge=1)


class ProsodyFixRequest(BaseModel):
    section_id: str | None = Field(default=None, description="If omitted, processes all unlocked sections.")
    lyrics_lines: list[str] | None = Field(default=None, description="Optional updated lyrics for target section.")
    apply_fix: bool = Field(default=True, description="True: auto-repair tone/Mora/stress conflicts; False: audit only.")
    expected_revision: int | None = Field(default=None, ge=1)
    repair_source: Literal["manual_edit", "auto_repair"] = Field(default="manual_edit")


class PatternSyncRequest(BaseModel):
    section_id: str = Field(..., min_length=1)
    direction: Literal["dsl_to_notes", "notes_to_dsl"] = Field(default="dsl_to_notes")
    pattern_dsl: str | None = None
    melody_notes: list[dict[str, Any]] | None = None
    expected_revision: int | None = Field(default=None, ge=1)


class BlueprintUpdateRequest(BaseModel):
    expected_revision: int | None = Field(default=None, ge=1)
    active_variant: Literal["A", "B", "C"] | None = None
    engine_mode: str | None = None
    blueprint: dict[str, Any] | None = None
    title: str | None = None
    bpm: int | None = Field(default=None, ge=48, le=220)
    key_root: str | None = None
    scale_mode: str | None = None
    language_mode: Literal["zh", "ja", "en", "zh_en", "ja_en"] | None = None
    vocal_gender: Literal["female", "male", "instrumental"] | None = None
    mood_x: float | None = Field(default=None, ge=0.0, le=1.0)
    mood_y: float | None = Field(default=None, ge=0.0, le=1.0)
    game_loop_mode: bool | None = None
    ambience_texture: str | None = None
    tracks_mix: list[dict[str, Any]] | None = None
    sections: list[dict[str, Any]] | None = None
    section_locks: dict[str, bool] | None = None


class PlusBridgeRequest(BaseModel):
    action: Literal["export", "import"] = Field(default="export")
    target_section_id: str | None = None
    task_mode: str = Field(default="english_idiomatic_lyrics_and_jazz_voicing")
    patch_payload: dict[str, Any] | str | None = None
    expected_revision: int | None = Field(default=None, ge=1)


class RenderRequest(BaseModel):
    engine_mode: str = Field(default="symbolic_whitebox")
    sample_rate: int = Field(default=DEFAULT_SAMPLE_RATE, ge=8000, le=96000)
    prefer_edge_tts: bool = Field(default=False)
    fallback_to_whitebox: bool = Field(default=True)
    run_qa: bool = Field(default=True)


class ExportRequest(BaseModel):
    create_zip: bool = Field(default=True)
    sample_rate: int = Field(default=DEFAULT_SAMPLE_RATE, ge=8000, le=96000)
    engine_mode: str | None = Field(default=None)


# ----------------------------------------------------------------------
# Internal Helpers
# ----------------------------------------------------------------------


def _artifact_url(project_id: str, rel_path: str) -> str:
    return f"/api/projects/{project_id}/files/{rel_path.lstrip('/')}"


def _project_view_payload(store: ProjectStore, project: str | SongProject) -> tuple[dict[str, Any], dict[str, str], dict[str, Any]]:
    """Builds release-state-consistent `(project_dict, artifact_urls, release_status)` for API responses."""
    from backend._project_transactions import read_project

    project_id = project if isinstance(project, str) else project.project_id
    try:
        with store.project_session(project_id, stable=True) as directory:
            project = read_project(directory)
            rel_status = evaluate_release_qualification(project, directory=directory)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    proj_dict = project.to_dict()
    proj_dict.pop("instance_id", None)
    proj_dict.pop("last_commit_tx", None)
    artifacts_view = dict(proj_dict.get("artifacts") or {})
    if not rel_status["qualified"]:
        artifacts_view.pop("bundle_zip", None)
    proj_dict["artifacts"] = artifacts_view
    proj_dict["release_status"] = rel_status
    urls = {
        key: _artifact_url(project.project_id, rel)
        for key, rel in artifacts_view.items()
        if rel
    }
    return proj_dict, urls, rel_status


def _load_project_or_404(store: ProjectStore, project_id: str) -> SongProject:
    try:
        return store.load_project(project_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def _assert_locked_sections_intact(
    persisted_sections: list[SectionSpec],
    candidate_sections: list[SectionSpec],
    *,
    project_id: str = "",
    allow_unlock_ids: set[str] | None = None,
) -> None:
    """Rejects deletion, content mutation, duplicate IDs, or implicit unlock of persisted locked sections."""
    try:
        validate_section_locks_invariance(
            persisted_sections,
            candidate_sections,
            project_id=project_id,
            allow_unlock_ids=allow_unlock_ids,
        )
    except LockedSectionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _reset_repair_after_manual_edit(project: SongProject, model_router: MultiModelRouter) -> None:
    """Uniformly resets auto-repair circuit-breaker counters after actual user content edits while keeping checkpoint."""
    project.repair_state = model_router.reset_repair_state_on_manual_edit(project.repair_state)
    project.retry_count = 0


def _refresh_variant_originality(store: ProjectStore, blueprint: WishBlueprint, active_variant: str) -> None:
    """Re-evaluates per-variant originality when a melody linked to a StyleDNA persona is modified."""
    dna_id = str(blueprint.style_dna_id or "").strip()
    if not dna_id:
        return
    persona = store.get_persona(dna_id)
    if persona is None:
        vrep = {"status": "review_required", "reason": "reference_persona_missing"}
    else:
        vrep = check_melody_originality(blueprint, persona.reference_melody_intervals)
    blueprint.provenance["originality_guard"] = {
        **vrep,
        "variant": active_variant,
        "style_dna_id": dna_id,
        "release_blocked": vrep["status"] in ("collision", "review_required"),
    }


def _save_project_checked(
    store: ProjectStore,
    project: SongProject,
    expected_revision: int | None = None,
    *,
    allow_unlock_ids: set[str] | None = None,
) -> SongProject:
    try:
        return store.save_project(
            project,
            expected_revision=expected_revision,
            allow_unlock_ids=allow_unlock_ids,
        )
    except RevisionConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


async def _read_upload_bounded(upload: UploadFile, max_bytes: int, chunk_size: int = 65536) -> bytes:
    """Streams an UploadFile in chunks with a strict upper byte limit to prevent OOM."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=413,
                detail=f"Uploaded file '{upload.filename or 'upload'}' exceeds limit of {max_bytes} bytes.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


class BudgetedUploadRoute(APIRoute):
    """Admit the request before FastAPI reads its form, including chunked uploads."""

    def get_route_handler(self):
        handle = super().get_route_handler()

        async def budgeted(request: Request):
            budget = request.app.state.upload_budget
            with budget.upload_job() as reserve:
                capacity_error = None

                async def receive():
                    nonlocal capacity_error
                    message = await request.receive()
                    if message["type"] == "http.request":
                        try:
                            reserve(len(message.get("body", b"")))
                        except HTTPException as exc:
                            capacity_error = exc
                            # Multipart parsing closes partially spooled files on this exception.
                            raise MultiPartException(exc.detail) from exc
                    return message

                try:
                    return await handle(Request(request.scope, receive=receive))
                except Exception:
                    if capacity_error is not None:
                        raise capacity_error
                    raise

        return budgeted


async def _stream_upload_to_file(
    upload: UploadFile,
    dest_path: Path,
    *,
    max_file_bytes: int,
    request_remaining_bytes: int | None = None,
    chunk_size: int = 65536,
) -> int:
    """Streams a multipart file under per-file, per-request, and staging byte caps."""
    total = 0
    with safe_open_exclusive_write_binary(dest_path.parent, dest_path.name) as fh:
        while True:
            chunk = await upload.read(chunk_size)
            if not chunk:
                break
            n = len(chunk)
            if total + n > max_file_bytes:
                raise HTTPException(
                    status_code=413,
                    detail=f"Uploaded file '{upload.filename or 'upload'}' exceeds per-file byte limit ({max_file_bytes}).",
                )
            if request_remaining_bytes is not None and total + n > request_remaining_bytes:
                raise HTTPException(
                    status_code=413,
                    detail="Total upload size for this request exceeds allowed byte limit.",
                )
            fh.write(chunk)
            total += n
    return total


def _parse_artifact_range(header: str, file_size: int) -> tuple[int, int]:
    match = re.fullmatch(r"bytes=([0-9]*)-([0-9]*)", header.strip(), flags=re.IGNORECASE)
    if match is not None and file_size > 0:
        first, last = match.groups()

        def bounded_offset(value: str) -> int:
            digits = value.lstrip("0") or "0"
            if len(digits) > len(str(file_size)):
                return file_size
            return min(int(digits), file_size)

        if first:
            start = bounded_offset(first)
            end = min(bounded_offset(last), file_size - 1) if last else file_size - 1
            if start <= end:
                return start, end
        elif last:
            length = bounded_offset(last)
            if length:
                return file_size - length, file_size - 1

    raise HTTPException(
        status_code=416,
        detail="Requested Range Not Satisfiable.",
        headers={"Content-Range": f"bytes */{file_size}"},
    )


@contextmanager
def _upload_staging_directory(prefix: str):
    parent = Path(tempfile.gettempdir())
    name = f"{prefix}{uuid.uuid4().hex}"
    with directory_session(parent) as root:
        target_identity = None
        try:
            with root.new_directory(name) as directory:
                target_identity = directory.identity
                yield parent / name
        finally:
            if target_identity is not None:
                try:
                    root.remove(name, expected=target_identity, recursive=True)
                except (OSError, ValueError):
                    pass


def _resolve_committed_source_dir(store: ProjectStore, project: SongProject, scope: str) -> Path | None:
    """Resolves the verified committed generation directory for `audio` or `export` (with legacy fallback)."""
    cred = project.render_manifests.get(scope)
    if isinstance(cred, dict) and cred.get("generation_dir"):
        try:
            cand = store.resolve_artifact_path(project.project_id, str(cred["generation_dir"]))
            if cand.is_dir():
                return cand
        except ValueError:
            return None
    # Legacy fallback for older projects without `generation_dir`
    try:
        legacy = store._safe_subdir(project.project_id, scope, create=False)
        return legacy if legacy.is_dir() else None
    except (FileNotFoundError, ValueError):
        return None


def _rewrite_path_base(raw_path: str, old_root: Path, new_root: Path) -> str:
    if not raw_path:
        return ""
    rel = Path(raw_path).resolve().relative_to(old_root.resolve())
    return str(new_root / rel)


def _render_and_attach(
    store: ProjectStore,
    audio_router: AudioEngineRouter,
    project: SongProject,
    engine_mode: str,
    sample_rate: int,
    prefer_edge_tts: bool,
    fallback_to_whitebox: bool,
    run_qa: bool,
) -> tuple[dict[str, Any], dict[str, Any], SongProject]:
    bp_snapshot = WishBlueprint.from_dict(project.blueprint.to_dict())
    bp_hash = compute_blueprint_hash(bp_snapshot)
    base_rev = int(project.revision)
    active_variant = project.active_variant or "A"

    with store.prepared_stage(project, "audio") as stage:
        stage_dir, final_gen_dir, gen_id = stage.path, stage.final, stage.generation
        gen_rel_dir = f"audio/{gen_id}"
        render_res = audio_router.render_project_audio(
            blueprint=bp_snapshot,
            output_dir=stage_dir,
            engine_mode=engine_mode,
            sample_rate=sample_rate,
            prefer_edge_tts=prefer_edge_tts,
            fallback_to_whitebox=fallback_to_whitebox,
        )
        actual_engine = str(render_res.get("engine", engine_mode))
        audio_cred = build_render_credential(
            blueprint=bp_snapshot,
            audio_dir=stage_dir,
            engine_mode=actual_engine,
            requested_engine=engine_mode,
            sample_rate=int(render_res.get("sample_rate", sample_rate)),
            scope="audio",
            generation_id=gen_id,
            active_variant=active_variant,
        )
        audio_cred["generation_dir"] = gen_rel_dir
        audio_cred["source_revision"] = base_rev

        qa_dict: dict[str, Any] = {}
        if run_qa:
            qa_report = run_audio_qa_gate(
                blueprint=bp_snapshot,
                audio_or_wav_path=render_res["master_wav"],
                sample_rate=int(audio_cred["sample_rate"]),
            )
            qa_dict = qa_report.to_dict()

        updates = render_commit_updates(render_res, audio_cred, gen_rel_dir, actual_engine, qa_dict if run_qa else None)
        try:
            committed_proj = store.commit_artifacts(project, expected_blueprint_hash=bp_hash, stage=stage, updates=updates)
        except RevisionConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        audio_cred = committed_proj.render_manifests["audio"]

        # Rewrite returned absolute paths to point to the promoted immutable generation directory
        render_res["generation_id"] = gen_id
        render_res["master_wav"] = str(final_gen_dir / "master.wav")
        render_res["stem_wavs"] = {
            k: str(final_gen_dir / "stems" / f"{k}.wav") for k in render_res.get("stem_wavs", {}).keys()
        }
        render_res["game_layer_wavs"] = {
            k: str(final_gen_dir / "game_layers" / f"{k}.wav") for k in render_res.get("game_layer_wavs", {}).keys()
        }
        if render_res.get("whitebox_reference_wav"):
            render_res["whitebox_reference_wav"] = str(final_gen_dir / "master_whitebox.wav")
        render_res["render_credential"] = audio_cred
        return render_res, qa_dict, committed_proj


# ----------------------------------------------------------------------
# FastAPI Application Factory
# ----------------------------------------------------------------------


def create_app(
    workspace_root: str | Path | None = None,
    projects_dir: str | Path | None = None,
    packs_dir: str | Path | None = None,
    local_gpu_url: str | None = None,
    max_inflight_upload_jobs: int = MAX_INFLIGHT_UPLOAD_JOBS,
    max_inflight_upload_bytes: int = MAX_INFLIGHT_UPLOAD_BYTES,
) -> FastAPI:
    ws_root = Path(workspace_root) if workspace_root else DEFAULT_WORKSPACE_ROOT
    store = ProjectStore(projects_dir or (ws_root / "projects"), bind_root=True)
    pack_reg = PackRegistry(packs_dir or (ws_root / "packs"))
    model_router = MultiModelRouter()
    audio_router = AudioEngineRouter(local_gpu_url=local_gpu_url, workspace_root=ws_root)
    frontend_dir = ws_root / "frontend"

    app = FastAPI(
        title="MuseWish Studio API",
        version=CORE_VERSION,
        description="Local-first trilingual AI music creation & white-box DAW backend (100% MIT Clean-Room).",
    )

    @app.exception_handler(TimeoutError)
    async def busy_project(_request: Request, exc: TimeoutError) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": str(exc)})

    @app.exception_handler(RevisionConflictError)
    async def stale_project(_request: Request, exc: RevisionConflictError) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(exc)})
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:8765",
            "http://localhost:8765",
            "http://127.0.0.1:3000",
            "http://localhost:3000",
            "null",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Expose core service handles on app.state for programmatic inspection and tests
    app.state.workspace_root = ws_root
    app.state.store = store
    app.state.pack_registry = pack_reg
    app.state.model_router = model_router
    app.state.audio_router = audio_router
    dsp_executor = ThreadPoolExecutor(max_workers=MAX_CONCURRENT_DSP_JOBS, thread_name_prefix="mw_dsp")
    dsp_thread_sem = threading.Semaphore(MAX_CONCURRENT_DSP_JOBS)
    upload_budget = UploadBudgetGuard(max_jobs=max_inflight_upload_jobs, max_bytes=max_inflight_upload_bytes)
    app.state.dsp_executor = dsp_executor
    app.state.upload_budget = upload_budget

    # ------------------------------------------------------------------
    # Health, Packs & 3-Core Engine Status
    # ------------------------------------------------------------------

    @app.get("/api/health")
    def get_health() -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "musewish-studio-backend",
            "version": CORE_VERSION,
            "license": "MIT",
            "projects_dir": str(store.projects_dir),
            "packs_count": len(pack_reg.list_packs()),
            "frontend_mounted": frontend_dir.is_dir() and (frontend_dir / "index.html").is_file(),
        }

    @app.get("/api/packs")
    def list_packs() -> dict[str, Any]:
        pack_reg.reload()
        return {"packs": pack_reg.list_packs()}

    @app.get("/api/packs/{pack_id}")
    def get_pack_detail(pack_id: str) -> dict[str, Any]:
        packs = {p["id"]: p for p in pack_reg.list_packs()}
        if pack_id not in packs:
            raise HTTPException(status_code=404, detail=f"Pack '{pack_id}' not found.")
        raw = dict(pack_reg.get_pack(pack_id))
        raw.pop("_source_path", None)
        return {"pack": raw}

    @app.get("/api/engines/status")
    def get_engines_status() -> dict[str, Any]:
        return {
            **audio_router.get_engines_status(),
            "model_routing": model_router.full_status_snapshot(),
        }

    # ------------------------------------------------------------------
    # Project CRUD & Blueprint / Mixer Editing
    # ------------------------------------------------------------------

    @app.get("/api/projects")
    def list_projects() -> dict[str, Any]:
        try:
            return {"projects": store.list_projects()}
        except (ValueError, OSError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/projects/{project_id}")
    def get_project(project_id: str) -> dict[str, Any]:
        proj_dict, urls, rel_status = _project_view_payload(store, project_id)
        return {
            "project": proj_dict,
            "artifact_urls": urls,
            "release_status": rel_status,
        }

    @app.delete("/api/projects/{project_id}")
    def delete_project(project_id: str) -> dict[str, Any]:
        try:
            deleted = store.delete_project(project_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
        return {"deleted": True, "project_id": project_id}

    @app.put("/api/projects/{project_id}/blueprint")
    @app.patch("/api/projects/{project_id}")
    def update_project_blueprint(project_id: str, req: BlueprintUpdateRequest) -> dict[str, Any]:
        proj = _load_project_or_404(store, project_id)
        if req.expected_revision is not None and int(req.expected_revision) != int(proj.revision):
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Revision conflict for project '{project_id}': expected revision {req.expected_revision}, "
                    f"current revision is {proj.revision}."
                ),
            )

        if req.engine_mode is not None:
            proj.engine_mode = req.engine_mode

        if req.active_variant is not None and req.active_variant != proj.active_variant:
            if req.active_variant not in proj.variants:
                raise HTTPException(
                    status_code=400,
                    detail=f"Variant '{req.active_variant}' not available in project '{project_id}'.",
                )
            proj.variants[proj.active_variant] = proj.blueprint.to_dict()
            proj.active_variant = req.active_variant
            proj.blueprint = WishBlueprint.from_dict(proj.variants[req.active_variant], strict=False)

        # Immutable authoritative persisted snapshot of the target variant's sections BEFORE any request mutation
        persisted_sections = [SectionSpec.from_dict(s.to_dict(), strict=False) for s in proj.blueprint.sections]
        persisted_locked_ids = {s.id for s in persisted_sections if s.locked}

        # Explicit unlock MUST be submitted separately (not combined with blueprint/sections mutations)
        requested_unlock_ids: set[str] = set()
        if req.section_locks is not None:
            for sid, locked_val in req.section_locks.items():
                if not bool(locked_val) and sid in persisted_locked_ids:
                    requested_unlock_ids.add(sid)
        if requested_unlock_ids and (req.blueprint is not None or req.sections is not None):
            raise HTTPException(
                status_code=409,
                detail=(
                    "Cannot unlock locked sections and submit blueprint/sections edits in the same request; "
                    "submit explicit section_locks unlock separately first."
                ),
            )

        if req.blueprint is not None:
            try:
                incoming_bp = WishBlueprint.from_dict(req.blueprint, strict=True)
            except (ValueError, TypeError) as exc:
                raise HTTPException(status_code=400, detail=f"Invalid blueprint payload: {exc}") from exc
            # The selected saved variant owns its reference and verdict. Imported provenance is untrusted.
            persisted_guard = proj.blueprint.provenance.get("originality_guard")
            legacy_reference = persisted_guard.get("style_dna_id") if isinstance(persisted_guard, dict) else ""
            incoming_bp.style_dna_id = proj.blueprint.style_dna_id.strip() or str(legacy_reference or "").strip()
            incoming_bp.provenance.pop("originality_guard", None)
            proj.blueprint = incoming_bp

        bp = proj.blueprint
        if req.title is not None:
            bp.title = req.title
        if req.bpm is not None:
            bp.bpm = req.bpm
        if req.key_root is not None:
            bp.key_root = req.key_root
        if req.scale_mode is not None:
            bp.scale_mode = req.scale_mode
        if req.language_mode is not None:
            bp.language_mode = req.language_mode
        if req.vocal_gender is not None:
            bp.vocal_gender = req.vocal_gender
        if req.mood_x is not None:
            bp.mood_x = round(req.mood_x, 2)
        if req.mood_y is not None:
            bp.mood_y = round(req.mood_y, 2)
        if req.game_loop_mode is not None:
            bp.game_loop_mode = req.game_loop_mode
        if req.ambience_texture is not None:
            bp.ambience_texture = req.ambience_texture
        if req.tracks_mix is not None:
            bp.tracks_mix = [TrackMixSpec.from_dict(t) for t in req.tracks_mix]
        if req.sections is not None:
            try:
                incoming_secs = [SectionSpec.from_dict(s, strict=True) for s in req.sections]
            except (ValueError, TypeError) as exc:
                raise HTTPException(status_code=400, detail=f"Invalid sections payload: {exc}") from exc
            bp.sections = incoming_secs
        if req.section_locks is not None:
            sec_by_id = {s.id: s for s in bp.sections}
            for sid, locked_val in req.section_locks.items():
                if sid not in sec_by_id:
                    raise HTTPException(status_code=404, detail=f"Section '{sid}' not found.")
                sec_by_id[sid].locked = bool(locked_val)

        # Single authoritative check against immutable persisted locked-section snapshot on FINAL candidate blueprint
        _assert_locked_sections_intact(
            persisted_sections,
            bp.sections,
            project_id=project_id,
            allow_unlock_ids=requested_unlock_ids,
        )

        # Re-evaluate originality if melody/sections/blueprint changed on a persona-linked variant
        if req.blueprint is not None or req.sections is not None:
            _refresh_variant_originality(store, bp, proj.active_variant)

        # User manual edits uniformly reset auto-repair circuit-breaker streak
        _reset_repair_after_manual_edit(proj, model_router)

        _save_project_checked(
            store,
            proj,
            expected_revision=req.expected_revision,
            allow_unlock_ids=requested_unlock_ids,
        )
        proj_dict, urls, rel_status = _project_view_payload(store, proj)
        return {
            "project": proj_dict,
            "artifact_urls": urls,
            "release_status": rel_status,
        }

    # ------------------------------------------------------------------
    # Wish Composition, Local Re-Wish, Single-Track Reroll, Prosody & DSL
    # ------------------------------------------------------------------

    @app.post("/api/wish")
    def create_wish_project(req: WishRequest) -> dict[str, Any]:
        style_dna: StyleDNA | None = None
        if req.style_dna_id:
            style_dna = store.get_persona(req.style_dna_id)
            if style_dna is None:
                raise HTTPException(status_code=404, detail=f"StyleDNA persona '{req.style_dna_id}' not found.")

        if req.generate_variants:
            variants = generate_wish_variants(
                wish_text=req.wish_text,
                genre_pack_id=req.genre_pack_id,
                language_mode=req.language_mode,
                vocal_gender=req.vocal_gender,
                mood_x=req.mood_x,
                mood_y=req.mood_y,
                game_loop_mode=req.game_loop_mode,
                style_dna=style_dna,
                packs_dir=str(pack_reg.packs_dir),
            )
            if req.bpm_override or req.key_override:
                for vbp in variants.values():
                    if req.bpm_override:
                        vbp.bpm = req.bpm_override
                    if req.key_override:
                        vbp.key_root = req.key_override
            primary_bp = variants["A"]
        else:
            primary_bp = compose_wish_blueprint(
                wish_text=req.wish_text,
                genre_pack_id=req.genre_pack_id,
                language_mode=req.language_mode,
                vocal_gender=req.vocal_gender,
                mood_x=req.mood_x,
                mood_y=req.mood_y,
                bpm_override=req.bpm_override,
                key_override=req.key_override,
                game_loop_mode=req.game_loop_mode,
                variant_key="A",
                style_dna=style_dna,
                packs_dir=str(pack_reg.packs_dir),
                router=model_router,
            )
            variants = {"A": primary_bp}

        originality_report: dict[str, Any] | None = None
        if style_dna is not None:
            variant_orig_reports: dict[str, dict[str, Any]] = {}
            collision_variants: list[str] = []
            for vkey, vbp in variants.items():
                vrep = check_melody_originality(vbp, style_dna.reference_melody_intervals)
                enriched = {
                    **vrep,
                    "variant": vkey,
                    "style_dna_id": style_dna.id,
                    "release_blocked": vrep.get("status") == "collision",
                }
                vbp.provenance["originality_guard"] = enriched
                variant_orig_reports[vkey] = enriched
                if vrep.get("status") == "collision":
                    collision_variants.append(vkey)
            primary_orig = variant_orig_reports.get("A", next(iter(variant_orig_reports.values())))
            if collision_variants:
                overall_orig_status = "collision"
            elif any(r.get("status") == "passed" for r in variant_orig_reports.values()):
                overall_orig_status = "passed"
            else:
                overall_orig_status = "insufficient_evidence"
            originality_report = {
                **primary_orig,
                "overall_status": overall_orig_status,
                "collision_variants": collision_variants,
                "variants": variant_orig_reports,
            }

        try:
            proj = store.create_project(
                blueprint=primary_bp,
                variants=variants,
                active_variant="A",
                engine_mode=req.engine_mode,
                project_id=req.project_id,
            )
        except ProjectExistsError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        render_res: dict[str, Any] | None = None
        if req.auto_render:
            with dsp_thread_sem:
                render_res, _, proj = _render_and_attach(
                    store=store,
                    audio_router=audio_router,
                    project=proj,
                    engine_mode=req.engine_mode,
                    sample_rate=req.sample_rate,
                    prefer_edge_tts=False,
                    fallback_to_whitebox=True,
                    run_qa=True,
                )

        all_lines = [ln for sec in proj.blueprint.sections for ln in sec.lyrics_lines]
        proj_dict, urls, rel_status = _project_view_payload(store, proj)
        return {
            "project_id": proj.project_id,
            "project": proj_dict,
            "artifact_urls": urls,
            "release_status": rel_status,
            "lyric_lint": lint_lyrics_lines(all_lines),
            "originality_check": originality_report,
            "render_result": render_res,
        }

    @app.post("/api/projects/{project_id}/rewish")
    def rewish_section(project_id: str, req: LocalRewishRequest) -> dict[str, Any]:
        proj = _load_project_or_404(store, project_id)
        if req.repair_source == "auto_repair" and proj.repair_state.get("circuit_broken"):
            proj_dict, _, _ = _project_view_payload(store, proj)
            return {
                "project_id": proj.project_id,
                "rewish_report": {
                    "modified": False,
                    "circuit_broken": True,
                    "reason": (
                        f"Auto-repair circuit breaker active ({proj.repair_state.get('stop_reason')}); "
                        "checkpoint saved for manual intervention."
                    ),
                },
                "repair_state": proj.repair_state,
                "project": proj_dict,
            }

        persisted_sections = [SectionSpec.from_dict(s.to_dict(), strict=False) for s in proj.blueprint.sections]
        prev_score = float(evaluate_g4_prosody_and_lyrics(proj.blueprint).get("score", 0.0))
        try:
            updated_bp, report = apply_local_rewish(
                blueprint=proj.blueprint,
                target_section_id=req.target_section_id,
                rewish_instruction=req.rewish_instruction,
                new_lyrics_lines=req.new_lyrics_lines,
                new_chord_symbols=req.new_chord_symbols,
                energy_delta=req.energy_delta,
                packs_dir=str(pack_reg.packs_dir),
            )
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        if report.get("modified"):
            _assert_locked_sections_intact(persisted_sections, updated_bp.sections, project_id=project_id)
            proj.blueprint = updated_bp
            _refresh_variant_originality(store, proj.blueprint, proj.active_variant)
            new_score = float(evaluate_g4_prosody_and_lyrics(proj.blueprint).get("score", 0.0))
            if req.repair_source == "auto_repair":
                proj.repair_state = model_router.record_repair_round(
                    proj.repair_state,
                    prev_score=prev_score,
                    new_score=new_score,
                    source="auto_repair",
                    checkpoint_revision=int(proj.revision) + 1,
                    checkpoint_blueprint_hash=compute_blueprint_hash(proj.blueprint),
                )
                proj.retry_count = int(proj.repair_state.get("rounds_run", 0))
            else:
                _reset_repair_after_manual_edit(proj, model_router)
            _save_project_checked(store, proj, expected_revision=req.expected_revision)

        proj_dict, _, _ = _project_view_payload(store, proj)
        return {
            "project_id": proj.project_id,
            "rewish_report": report,
            "repair_state": proj.repair_state,
            "project": proj_dict,
        }

    @app.post("/api/projects/{project_id}/reroll-track")
    def reroll_track(project_id: str, req: RerollTrackRequest) -> dict[str, Any]:
        proj = _load_project_or_404(store, project_id)
        persisted_sections = [SectionSpec.from_dict(s.to_dict(), strict=False) for s in proj.blueprint.sections]
        if req.section_id:
            target_sec = next((s for s in proj.blueprint.sections if s.id == req.section_id), None)
            if target_sec is None:
                raise HTTPException(status_code=404, detail=f"Section '{req.section_id}' not found.")
            if target_sec.locked:
                raise HTTPException(status_code=409, detail=f"Section '{req.section_id}' is locked.")
        salt = req.seed_salt or f"reroll_{uuid.uuid4().hex[:8]}"
        updated_bp = reroll_single_track(
            blueprint=proj.blueprint,
            track_name=req.track_name,
            seed_salt=salt,
            section_id=req.section_id,
            packs_dir=str(pack_reg.packs_dir),
        )
        _assert_locked_sections_intact(persisted_sections, updated_bp.sections, project_id=project_id)
        proj.blueprint = updated_bp
        if req.track_name in ("vocal", "melody"):
            _refresh_variant_originality(store, proj.blueprint, proj.active_variant)
        # Manual single-track reroll resets auto-repair circuit breaker (P1-08)
        _reset_repair_after_manual_edit(proj, model_router)
        _save_project_checked(store, proj, expected_revision=req.expected_revision)
        proj_dict, _, _ = _project_view_payload(store, proj)
        return {
            "project_id": proj.project_id,
            "rerolled_track": req.track_name,
            "section_id": req.section_id,
            "seed_salt": salt,
            "repair_state": proj.repair_state,
            "project": proj_dict,
        }

    @app.post("/api/projects/{project_id}/prosody-fix")
    def prosody_fix(project_id: str, req: ProsodyFixRequest) -> dict[str, Any]:
        proj = _load_project_or_404(store, project_id)
        bp = proj.blueprint
        persisted_sections = [SectionSpec.from_dict(s.to_dict(), strict=False) for s in bp.sections]
        targets = [s for s in bp.sections if (req.section_id is None or s.id == req.section_id)]
        if req.section_id and not targets:
            raise HTTPException(status_code=404, detail=f"Section '{req.section_id}' not found.")

        # Audit-only mode (`apply_fix=False`): evaluate strictly on copies, ZERO mutation, ZERO persistence!
        if not req.apply_fix:
            reports: dict[str, dict[str, Any]] = {}
            all_lines_copy: list[str] = []
            for sec in bp.sections:
                sec_copy = SectionSpec.from_dict(sec.to_dict())
                if req.lyrics_lines is not None and (req.section_id is not None and sec.id == req.section_id) and not sec_copy.locked:
                    sec_copy.lyrics_lines = [ln.strip() for ln in req.lyrics_lines if ln.strip()]
                all_lines_copy.extend(sec_copy.lyrics_lines)
                if req.section_id is None or sec.id == req.section_id:
                    if sec_copy.lyrics_lines:
                        reports[sec.id] = evaluate_and_align_section(sec_copy, language_mode=bp.language_mode)
            lint_res = lint_lyrics_lines(all_lines_copy)
            proj_dict, _, _ = _project_view_payload(store, proj)
            return {
                "project_id": proj.project_id,
                "applied_fix": False,
                "mutated": False,
                "section_reports": reports,
                "lyric_lint": lint_res,
                "repair_state": proj.repair_state,
                "project": proj_dict,
            }

        # Apply mode (`apply_fix=True`): check lock on explicit target & auto-repair circuit breaker
        if req.section_id and targets[0].locked:
            raise HTTPException(status_code=409, detail=f"Section '{req.section_id}' is locked.")

        if req.repair_source == "auto_repair" and proj.repair_state.get("circuit_broken"):
            all_lines = [ln for sec in bp.sections for ln in sec.lyrics_lines]
            proj_dict, _, _ = _project_view_payload(store, proj)
            return {
                "project_id": proj.project_id,
                "applied_fix": False,
                "mutated": False,
                "circuit_broken": True,
                "stop_reason": proj.repair_state.get("stop_reason"),
                "checkpoint": proj.repair_state.get("checkpoint"),
                "section_reports": {},
                "lyric_lint": lint_lyrics_lines(all_lines),
                "repair_state": proj.repair_state,
                "project": proj_dict,
            }

        prev_g4_score = float(evaluate_g4_prosody_and_lyrics(bp).get("score", 0.0))
        reports = {}
        any_mutated = False
        for sec in targets:
            if sec.locked:
                # Never mutate locked sections; evaluate on copy only
                if sec.lyrics_lines:
                    sec_copy = SectionSpec.from_dict(sec.to_dict())
                    reports[sec.id] = evaluate_and_align_section(sec_copy, language_mode=bp.language_mode)
                continue
            if req.lyrics_lines is not None and (req.section_id is None or sec.id == req.section_id):
                sec.lyrics_lines = [ln.strip() for ln in req.lyrics_lines if ln.strip()]
                any_mutated = True
            if not sec.lyrics_lines:
                continue
            rep = auto_fix_section_prosody(
                sec,
                key_root=bp.key_root,
                scale_mode=bp.scale_mode,
                language_mode=bp.language_mode,
            )
            sec.pattern_dsl = notes_to_musepattern(
                sec.melody_notes,
                key_root=bp.key_root,
                scale_mode=bp.scale_mode,
                bars=sec.bars,
            )
            any_mutated = True
            reports[sec.id] = rep

        all_lines = [ln for sec in bp.sections for ln in sec.lyrics_lines]
        lint_res = lint_lyrics_lines(all_lines)
        new_g4_score = float(evaluate_g4_prosody_and_lyrics(bp).get("score", 0.0))

        if any_mutated or req.repair_source == "auto_repair":
            _assert_locked_sections_intact(persisted_sections, bp.sections, project_id=project_id)
            bp.provenance["lyric_linter"] = lint_res
            if any_mutated:
                _refresh_variant_originality(store, bp, proj.active_variant)
            if req.repair_source == "auto_repair":
                proj.repair_state = model_router.record_repair_round(
                    proj.repair_state,
                    prev_score=prev_g4_score,
                    new_score=new_g4_score,
                    source="auto_repair",
                    checkpoint_revision=int(proj.revision) + 1,
                    checkpoint_blueprint_hash=compute_blueprint_hash(bp),
                )
                proj.retry_count = int(proj.repair_state.get("rounds_run", 0))
            else:
                _reset_repair_after_manual_edit(proj, model_router)
            _save_project_checked(store, proj, expected_revision=req.expected_revision)

        proj_dict, _, _ = _project_view_payload(store, proj)
        return {
            "project_id": proj.project_id,
            "applied_fix": True,
            "mutated": any_mutated,
            "circuit_broken": bool(proj.repair_state.get("circuit_broken", False)),
            "stop_reason": proj.repair_state.get("stop_reason", ""),
            "checkpoint": proj.repair_state.get("checkpoint"),
            "section_reports": reports,
            "lyric_lint": lint_res,
            "repair_state": proj.repair_state,
            "project": proj_dict,
        }

    @app.post("/api/projects/{project_id}/pattern-sync")
    def sync_musepattern(project_id: str, req: PatternSyncRequest) -> dict[str, Any]:
        proj = _load_project_or_404(store, project_id)
        bp = proj.blueprint
        persisted_sections = [SectionSpec.from_dict(s.to_dict(), strict=False) for s in bp.sections]
        sec = next((s for s in bp.sections if s.id == req.section_id), None)
        if sec is None:
            raise HTTPException(status_code=404, detail=f"Section '{req.section_id}' not found.")
        if sec.locked:
            raise HTTPException(status_code=409, detail=f"Section '{req.section_id}' is locked.")

        if req.direction == "dsl_to_notes":
            dsl = req.pattern_dsl if req.pattern_dsl is not None else sec.pattern_dsl
            sec.pattern_dsl = dsl
            sec.melody_notes = musepattern_to_notes(
                dsl,
                key_root=bp.key_root,
                scale_mode=bp.scale_mode,
            )
        else:
            notes = req.melody_notes if req.melody_notes is not None else sec.melody_notes
            sec.melody_notes = notes
            sec.pattern_dsl = notes_to_musepattern(
                notes,
                key_root=bp.key_root,
                scale_mode=bp.scale_mode,
                bars=sec.bars,
            )

        if sec.lyrics_lines:
            evaluate_and_align_section(sec, language_mode=bp.language_mode)
        _assert_locked_sections_intact(persisted_sections, bp.sections, project_id=project_id)
        _refresh_variant_originality(store, bp, proj.active_variant)
        # Manual pattern-sync edit resets auto-repair circuit breaker (P1-08)
        _reset_repair_after_manual_edit(proj, model_router)
        _save_project_checked(store, proj, expected_revision=req.expected_revision)
        proj_dict, _, _ = _project_view_payload(store, proj)
        return {
            "project_id": proj.project_id,
            "section_id": sec.id,
            "pattern_dsl": sec.pattern_dsl,
            "melody_notes": sec.melody_notes,
            "repair_state": proj.repair_state,
            "project": proj_dict,
        }

    # ------------------------------------------------------------------
    # Hum-to-Song Audio Alchemy & Reference Style DNA Learning
    # ------------------------------------------------------------------

    uploads = APIRouter(route_class=BudgetedUploadRoute)

    @uploads.post("/api/hum-to-song")
    async def hum_to_song(
        file: UploadFile = File(...),
        wish_text: str = Form("根据哼唱动机编配温暖律动编曲"),
        genre_pack_id: str | None = Form(None),
        language_mode: str = Form("zh"),
        vocal_gender: str = Form("female"),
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
                        wish_text=wish_text,
                        genre_pack_id=genre_pack_id or None,
                        language_mode=language_mode,
                        vocal_gender=vocal_gender,
                        packs_dir=str(pack_reg.packs_dir),
                    )

            loop = asyncio.get_running_loop()
            try:
                bp, motif = await loop.run_in_executor(dsp_executor, _analyze_hum_blocking)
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

                render_res, _, proj = await loop.run_in_executor(dsp_executor, _render_hum_blocking)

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
                                    persona_name=persona_name if len(staged_files) == 1 else None,
                                )
                            )
                    return out_dnas

            loop = asyncio.get_running_loop()
            try:
                extracted = await loop.run_in_executor(dsp_executor, _extract_style_blocking)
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

    @app.get("/api/style/personas")
    def list_personas() -> dict[str, Any]:
        return {"personas": [p.to_dict() for p in store.list_personas()]}

    @app.get("/api/style/personas/{dna_id}")
    def get_persona(dna_id: str) -> dict[str, Any]:
        dna = store.get_persona(dna_id)
        if dna is None:
            raise HTTPException(status_code=404, detail=f"StyleDNA persona '{dna_id}' not found.")
        return {"style_dna": dna.to_dict()}

    # ------------------------------------------------------------------
    # Zero-API-Fee ChatGPT Plus Co-Producer Bridge
    # ------------------------------------------------------------------

    @app.post("/api/projects/{project_id}/plus-bridge")
    def plus_coproducer_bridge(project_id: str, req: PlusBridgeRequest) -> dict[str, Any]:
        proj = _load_project_or_404(store, project_id)
        bp = proj.blueprint

        if req.action == "export":
            if req.target_section_id and not any(s.id == req.target_section_id for s in bp.sections):
                raise HTTPException(status_code=404, detail=f"Section '{req.target_section_id}' not found.")
            work_order = PlusCoProducerBridge.export_work_order(
                blueprint=bp,
                target_section_id=req.target_section_id,
                task_mode=req.task_mode,
            )
            return {
                "project_id": proj.project_id,
                "action": "export",
                "work_order": work_order,
            }

        # action == "import"
        if req.patch_payload is None:
            raise HTTPException(status_code=400, detail="`patch_payload` is required when action='import'.")
        if isinstance(req.patch_payload, str):
            try:
                patch_dict = json.loads(req.patch_payload)
            except json.JSONDecodeError as exc:
                raise HTTPException(status_code=400, detail=f"Invalid JSON in patch_payload: {exc}") from exc
        else:
            patch_dict = req.patch_payload

        if not isinstance(patch_dict, dict):
            raise HTTPException(status_code=400, detail="`patch_payload` must decode to a JSON object.")

        persisted_sections = [SectionSpec.from_dict(s.to_dict(), strict=False) for s in bp.sections]
        locked_ids = {s.id for s in persisted_sections if s.locked}
        requested_sids = [str(item.get("section_id", "")) for item in patch_dict.get("sections", []) if isinstance(item, dict)]
        skipped_locked_ids = [sid for sid in requested_sids if sid in locked_ids]

        updated_ids = PlusCoProducerBridge.apply_imported_patch(bp, patch_dict)
        prosody_reports: dict[str, Any] = {}
        for sec in bp.sections:
            if sec.id not in updated_ids:
                continue
            prev_v: list[int] | None = None
            for chord_obj in sec.chords:
                sym = str(chord_obj.get("symbol", "C"))
                voicing = build_smooth_chord_voicing(sym, prev_voicing=prev_v)
                chord_obj["midi_voicing"] = voicing
                prev_v = voicing
            if sec.lyrics_lines:
                prosody_reports[sec.id] = evaluate_and_align_section(sec, language_mode=bp.language_mode)

        _assert_locked_sections_intact(persisted_sections, bp.sections, project_id=project_id)

        all_lines = [ln for sec in bp.sections for ln in sec.lyrics_lines]
        lint_res = lint_lyrics_lines(all_lines)
        if updated_ids:
            bp.provenance["lyric_linter"] = lint_res
            bp.provenance["plus_bridge_last_import"] = {
                "updated_section_ids": updated_ids,
                "skipped_locked_section_ids": skipped_locked_ids,
            }
            _reset_repair_after_manual_edit(proj, model_router)
            _save_project_checked(store, proj, expected_revision=req.expected_revision)

        proj_dict, _, _ = _project_view_payload(store, proj)
        return {
            "project_id": proj.project_id,
            "action": "import",
            "updated_section_ids": updated_ids,
            "skipped_locked_section_ids": skipped_locked_ids,
            "prosody_reports": prosody_reports,
            "lyric_lint": lint_res,
            "repair_state": proj.repair_state,
            "project": proj_dict,
        }

    # ------------------------------------------------------------------
    # 3-Core Audio Render, 4-Gate QA & Commercial Multi-Format Export
    # ------------------------------------------------------------------

    @app.post("/api/projects/{project_id}/render")
    def render_project(project_id: str, req: RenderRequest) -> dict[str, Any]:
        proj = _load_project_or_404(store, project_id)
        try:
            with dsp_thread_sem:
                render_res, qa_dict, proj = _render_and_attach(
                    store=store,
                    audio_router=audio_router,
                    project=proj,
                    engine_mode=req.engine_mode,
                    sample_rate=req.sample_rate,
                    prefer_edge_tts=req.prefer_edge_tts,
                    fallback_to_whitebox=req.fallback_to_whitebox,
                    run_qa=req.run_qa,
                )
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        proj_dict, urls, rel_status = _project_view_payload(store, proj)
        return {
            "project_id": proj.project_id,
            "render_result": render_res,
            "qa_report": qa_dict,
            "artifact_urls": urls,
            "release_status": rel_status,
            "project": proj_dict,
        }

    @app.post("/api/projects/{project_id}/export")
    def export_project(project_id: str, req: ExportRequest) -> dict[str, Any]:
        proj = _load_project_or_404(store, project_id)

        bp_snapshot = WishBlueprint.from_dict(proj.blueprint.to_dict())
        current_hash = compute_blueprint_hash(bp_snapshot)
        base_rev = int(proj.revision)
        active_variant = proj.active_variant or "A"
        target_engine = req.engine_mode or proj.engine_mode or "symbolic_whitebox"

        # Reuse audio ONLY if a verified committed generation matches blueprint, engine, sample_rate, and SHA-256
        verified_src_dir: Path | None = None
        verified_src_cred: dict[str, Any] | None = None

        audio_src_dir = _resolve_committed_source_dir(store, proj, "audio")
        audio_cred = proj.render_manifests.get("audio")
        if audio_src_dir is not None:
            ok_audio, _ = verify_render_credential(
                audio_src_dir,
                expected_blueprint_hash=current_hash,
                expected_sample_rate=req.sample_rate,
                expected_engine_mode=target_engine,
                credential=audio_cred,
                require_game_layers=bool(bp_snapshot.game_loop_mode),
            )
            if ok_audio:
                verified_src_dir = audio_src_dir
                verified_src_cred = audio_cred

        if verified_src_dir is None:
            export_src_dir = _resolve_committed_source_dir(store, proj, "export")
            export_cred = proj.render_manifests.get("export")
            if export_src_dir is not None:
                ok_export, _ = verify_render_credential(
                    export_src_dir,
                    expected_blueprint_hash=current_hash,
                    expected_sample_rate=req.sample_rate,
                    expected_engine_mode=target_engine,
                    credential=export_cred,
                    require_game_layers=bool(bp_snapshot.game_loop_mode),
                )
                if ok_export:
                    verified_src_dir = export_src_dir
                    verified_src_cred = export_cred

        with store.prepared_stage(proj, "export") as stage:
            stage_dir, final_gen_dir, gen_id = stage.path, stage.final, stage.generation
            gen_rel_dir = f"export/{gen_id}"
            with dsp_thread_sem:
                try:
                    export_res = export_project_bundle(
                        blueprint=bp_snapshot,
                        export_dir=stage_dir,
                        source_audio_dir=verified_src_dir,
                        sample_rate=req.sample_rate,
                        create_zip=req.create_zip,
                        engine_mode=target_engine,
                        source_render_credential=verified_src_cred,
                        audio_router=audio_router,
                        publish_in_place=False,
                        active_variant=active_variant,
                        generation_id=gen_id,
                    )
                except QAEvaluationError as qa_exc:
                    store.revoke_release_qualification(
                        proj,
                        expected_blueprint_hash=current_hash,
                        reason=f"qa_exception: {qa_exc}",
                        lease=stage.lease,
                    )
                    raise HTTPException(status_code=500, detail=str(qa_exc)) from qa_exc

            staged_zip = str(export_res.get("bundle_zip") or "")
            zip_name = Path(staged_zip).name if staged_zip and Path(staged_zip).is_file() else ""
            has_release_zip = bool(zip_name and export_res.get("release_qualified"))

            exp_cred = dict(export_res["render_credential"])
            exp_cred["generation_id"] = gen_id
            exp_cred["generation_dir"] = gen_rel_dir
            exp_cred["active_variant"] = active_variant
            exp_cred["source_revision"] = base_rev
            exp_cred["bundle_zip_rel"] = f"{gen_rel_dir}/{zip_name}" if has_release_zip else ""
            exp_cred["release_qualified"] = bool(has_release_zip)

            updates = export_commit_updates(exp_cred, gen_rel_dir, zip_name if has_release_zip else "", export_res["qa_report"])
            artifact_rels = updates["artifacts"]
            try:
                proj = store.commit_artifacts(proj, expected_blueprint_hash=current_hash, stage=stage, updates=updates)
            except RevisionConflictError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            exp_cred = proj.render_manifests["export"]

            # Rewrite returned paths to the committed immutable generation directory
            export_res["export_dir"] = str(final_gen_dir)
            export_res["generation_id"] = gen_id
            export_res["master_wav"] = str(final_gen_dir / "master.wav")
            export_res["midi_path"] = str(final_gen_dir / "song.mid")
            export_res["lead_sheet_html"] = str(final_gen_dir / "lead_sheet.html")
            export_res["lyric_card_html"] = str(final_gen_dir / "lyric_card.html")
            export_res["blueprint_json"] = str(final_gen_dir / "blueprint.json")
            export_res["prompt_tags_txt"] = str(final_gen_dir / "prompt_tags.txt")
            export_res["qa_report_json"] = str(final_gen_dir / "qa_report.json")
            export_res["render_manifest_json"] = str(final_gen_dir / "render_manifest.json")
            export_res["bundle_zip"] = str(final_gen_dir / zip_name) if has_release_zip else ""
            export_res["render_credential"] = exp_cred

        proj_dict, urls, rel_status = _project_view_payload(store, proj)
        download_urls = {
            k: _artifact_url(proj.project_id, proj_dict["artifacts"][k])
            for k in artifact_rels
            if k in proj_dict["artifacts"]
        }
        return {
            "project_id": proj.project_id,
            "export_result": export_res,
            "download_urls": download_urls,
            "artifact_urls": urls,
            "release_status": rel_status,
            "project": proj_dict,
        }

    @app.get("/api/projects/{project_id}/files/{file_path:path}")
    def serve_project_file(project_id: str, file_path: str, request: Request) -> StreamingResponse:
        from backend._project_transactions import read_project

        target = Path(file_path)
        if target.is_absolute() or target.drive or not target.parts or any(part.startswith(".") for part in target.parts):
            raise HTTPException(status_code=400, detail="Invalid artifact path")
        norm_rel = target.as_posix()
        try:
            with store.project_session(project_id, stable=True) as directory:
                proj = read_project(directory)
                # 1. Release ZIP downloads MUST obey live committed release qualification
                if norm_rel.lower().endswith(".zip"):
                    rel_status = evaluate_release_qualification(proj, directory=directory)
                    if not rel_status["qualified"] or norm_rel != rel_status["bundle_zip"]:
                        raise HTTPException(
                            status_code=409,
                            detail=(
                                f"Release bundle '{norm_rel}' is not the current qualified release for project "
                                f"'{project_id}' ({rel_status['reason']})."
                            ),
                        )

                # 2. Generation-scoped paths (`audio/gen_*` or `export/gen_*`) must belong to a committed generation
                rel_parts = norm_rel.split("/")
                if len(rel_parts) >= 2 and rel_parts[0] in ("audio", "export") and rel_parts[1].startswith("gen_"):
                    gen_prefix = f"{rel_parts[0]}/{rel_parts[1]}"
                    committed_prefixes: set[str] = set()
                    for scope_cred in (proj.render_manifests or {}).values():
                        if isinstance(scope_cred, dict) and scope_cred.get("generation_dir"):
                            committed_prefixes.add(str(scope_cred["generation_dir"]).strip("/"))
                    for art_rel in (proj.artifacts or {}).values():
                        art_parts = str(art_rel).strip("/").split("/")
                        if len(art_parts) >= 2 and art_parts[1].startswith("gen_"):
                            committed_prefixes.add(f"{art_parts[0]}/{art_parts[1]}")
                    if gen_prefix not in committed_prefixes:
                        raise HTTPException(
                            status_code=404,
                            detail=f"Artifact '{norm_rel}' belongs to an uncommitted or superseded generation.",
                        )

                # 3. Single-handle TOCTOU-free open & streaming (with HTTP Range support for audio playback)
                fh = open_session_file(directory, norm_rel)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=f"Artifact '{file_path}' not found.") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        try:
            file_size = os.fstat(fh.fileno()).st_size
            media_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            range_headers = request.headers.getlist("range")
            start = 0
            end = max(0, file_size - 1)
            status_code = 200
            ascii_name = target.name.encode("ascii", "ignore").decode("ascii").strip() or "artifact"
            quoted_name = urllib.parse.quote(target.name, safe="")
            headers: dict[str, str] = {
                "Accept-Ranges": "bytes",
                "Content-Disposition": f"inline; filename=\"{ascii_name}\"; filename*=UTF-8''{quoted_name}",
            }

            if range_headers:
                start, end = _parse_artifact_range(",".join(range_headers), file_size)
                status_code = 206
                headers["Content-Range"] = f"bytes {start}-{end}/{file_size}"

            content_length = (end - start + 1) if file_size > 0 else 0
            headers["Content-Length"] = str(content_length)
            if start > 0:
                fh.seek(start)

            def _iter_handle(handle: Any, remaining: int) -> Iterator[bytes]:
                try:
                    left = remaining
                    while left > 0:
                        chunk = handle.read(min(65536, left))
                        if not chunk:
                            break
                        left -= len(chunk)
                        yield chunk
                finally:
                    try:
                        handle.close()
                    except OSError:
                        pass

            return StreamingResponse(
                _iter_handle(fh, content_length),
                status_code=status_code,
                media_type=media_type,
                headers=headers,
            )
        except Exception:
            try:
                fh.close()
            except OSError:
                pass
            raise

    # ------------------------------------------------------------------
    # Static Frontend Mount (M4 Obsidian Aurora Web DAW when present)
    # ------------------------------------------------------------------

    app.include_router(uploads)
    if frontend_dir.is_dir() and (frontend_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=str(frontend_dir), html=True), name="frontend")
    else:

        @app.get("/")
        def root_index() -> dict[str, Any]:
            return {
                "service": "MuseWish Studio Backend",
                "version": CORE_VERSION,
                "status": "ready",
                "frontend_mounted": False,
                "hint": "M4 Web DAW frontend (`frontend/index.html`) not yet built; REST API is live under `/api/*`.",
                "docs_url": "/docs",
            }

    return app


app = create_app()
