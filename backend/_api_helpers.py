"""Shared project and artifact rules used by MuseWish HTTP domain routes."""

from __future__ import annotations

import re
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from fastapi import HTTPException, UploadFile
from studio_core.model_router import MultiModelRouter
from studio_core.models import SectionSpec, SongProject, WishBlueprint
from studio_core.safe_fs import directory_session
from studio_core.style_learner import check_melody_originality
from ._project_transactions import history_stack, read_project
from .project_store import (
    LockedSectionError,
    ProjectStore,
    RevisionConflictError,
    evaluate_release_qualification,
    validate_section_locks_invariance,
)


MAX_HUM_UPLOAD_BYTES = 20 * 1024 * 1024       # 20 MiB per hum upload
MAX_STYLE_FILE_BYTES = 25 * 1024 * 1024       # 25 MiB per style reference file
MAX_STYLE_TOTAL_BYTES = 60 * 1024 * 1024      # 60 MiB total across multi-file style upload
MAX_STYLE_FILE_COUNT = 8


# ----------------------------------------------------------------------
# Internal Helpers
# ----------------------------------------------------------------------


def _artifact_url(project_id: str, rel_path: str) -> str:
    return f"/api/projects/{project_id}/files/{rel_path.lstrip('/')}"


def _project_view_payload(store: ProjectStore, project: str | SongProject, *, committed=False) -> tuple[dict[str, Any], dict[str, str], dict[str, Any]]:
    """Builds release-state-consistent `(project_dict, artifact_urls, release_status)` for API responses."""
    project_id = project if isinstance(project, str) else project.project_id
    try:
        if committed and isinstance(project, SongProject) and not project.artifacts.get("bundle_zip"):
            # The transaction already returned the exact published snapshot. ZIP
            # links still require the live qualification and file-handle check.
            rel_status = evaluate_release_qualification(project)
        else:
            with store.project_session(project_id, stable=True) as directory:
                project = read_project(directory)
                rel_status = evaluate_release_qualification(project, directory=directory)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    proj_dict = project.to_dict(copy_notes=False)
    proj_dict.pop("instance_id", None)
    proj_dict.pop("last_commit_tx", None)
    proj_dict.update(_history_depths(project))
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


def _history_depths(project: SongProject | None) -> dict[str, int]:
    return {f"{direction}_depth": len(history_stack(project, direction)) if project else 0
            for direction in ("undo", "redo")}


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
    history_action: str | None = None,
    summary: str = "",
) -> SongProject:
    try:
        return store.save_project(
            project,
            expected_revision=expected_revision,
            allow_unlock_ids=allow_unlock_ids,
            history_action=history_action,
            summary=summary,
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
