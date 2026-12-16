"""Project views and versioned blueprint and mixer mutations."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from fastapi import APIRouter, HTTPException
from studio_core.audio_qa_gate import evaluate_g4_prosody_and_lyrics
from studio_core.model_router import MultiModelRouter
from studio_core.models import SectionSpec, SongProject, TrackMixSpec, WishBlueprint
from studio_core.prosody_guard import evaluate_and_align_section
from .project_store import ProjectStore, RevisionConflictError
from ._api_models import (
    BlueprintUpdateRequest,
    ProjectMeta,
    DuplicateRequest,
    TrackPatch,
    SectionPatch,
)
from ._api_helpers import (
    _project_view_payload,
    _load_project_or_404,
    _assert_locked_sections_intact,
    _reset_repair_after_manual_edit,
    _refresh_variant_originality,
    _save_project_checked,
)


def register_project_routes(
    router: APIRouter, store: ProjectStore, model_router: MultiModelRouter,
) -> tuple[Callable[[str], dict[str, Any]], Callable[[str, int | None], SongProject]]:
    # ------------------------------------------------------------------
    # Project CRUD & Blueprint / Mixer Editing
    # ------------------------------------------------------------------

    @router.get("/api/projects")
    def list_projects() -> dict[str, Any]:
        try:
            return {"projects": store.list_projects()}
        except (ValueError, OSError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/api/projects/{project_id}")
    def get_project(project_id: str) -> dict[str, Any]:
        proj_dict, urls, rel_status = _project_view_payload(store, project_id)
        return {
            "project": proj_dict,
            "artifact_urls": urls,
            "release_status": rel_status,
        }

    @router.delete("/api/projects/{project_id}")
    def delete_project(project_id: str) -> dict[str, Any]:
        try:
            deleted = store.delete_project(project_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
        return {"deleted": True, "project_id": project_id}

    @router.patch("/api/projects/{project_id}/blueprint")
    @router.put("/api/projects/{project_id}/blueprint")
    @router.patch("/api/projects/{project_id}")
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
        try:
            from studio_core.audio.automation import validate_lanes
            from studio_core.lora import validate_name
            if req.automation_lanes is not None:
                bp.automation_lanes = validate_lanes(req.automation_lanes)
            if req.lora_id is not None:
                bp.lora_id = validate_name(req.lora_id) if req.lora_id else ""
            if req.lora_strength is not None:
                bp.lora_strength = req.lora_strength
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from exc
        if req.master_preset is not None:
            from studio_core.models import MASTER_PRESETS
            if req.master_preset not in MASTER_PRESETS:
                raise HTTPException(400, "Unknown master preset")
            bp.master_preset = req.master_preset
        if req.ambience_texture is not None:
            bp.ambience_texture = req.ambience_texture
        if req.form_preset is not None:
            bp.form_preset = req.form_preset
        if req.cover_strength is not None:
            bp.cover_strength = max(0.0, min(1.0, round(float(req.cover_strength), 2)))
        if req.tracks_mix is not None:
            try:
                bp.tracks_mix = [TrackMixSpec.from_dict(t) for t in req.tracks_mix]
            except (TypeError, ValueError) as exc:
                raise HTTPException(400, f"Invalid tracks_mix payload: {exc}") from exc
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

        g4 = None
        if req.sections is not None:
            for sec in bp.sections:
                if not sec.locked and sec.lyrics_lines and sec.melody_notes:
                    evaluate_and_align_section(sec,language_mode=bp.language_mode,time_sig=bp.time_sig,
                                               allow_synthetic_fill=False)
            g4 = evaluate_g4_prosody_and_lyrics(bp)

        if req.blueprint is not None or req.sections is not None:
            _refresh_variant_originality(store, bp, proj.active_variant)

        # User manual edits uniformly reset auto-repair circuit-breaker streak
        _reset_repair_after_manual_edit(proj, model_router)

        _save_project_checked(
            store,
            proj,
            expected_revision=req.expected_revision,
            allow_unlock_ids=requested_unlock_ids,
            summary="编辑蓝图",
        )
        proj_dict, urls, rel_status = _project_view_payload(store, proj)
        return {
            "g4":g4,
            "project": proj_dict,
            "artifact_urls": urls,
            "release_status": rel_status,
        }

    def _snapshot_for_edit(project_id: str, expected_revision: int | None) -> SongProject:
        project = _load_project_or_404(store, project_id)
        if expected_revision is not None and expected_revision != project.revision:
            raise RevisionConflictError(project_id, expected_revision, project.revision)
        return project

    @router.patch("/api/projects/{project_id}/meta")
    def update_meta(project_id: str, req: ProjectMeta) -> dict[str, Any]:
        title = req.title.strip()
        if not title:
            raise HTTPException(422, "标题不能为空")
        project = _snapshot_for_edit(project_id, req.expected_revision)
        project.blueprint.title = title
        _save_project_checked(store, project, summary="重命名歌曲")
        return get_project(project_id)

    @router.post("/api/projects/{project_id}/duplicate")
    def duplicate_project(project_id: str, req: DuplicateRequest | None = None) -> dict[str, Any]:
        req = req or DuplicateRequest()
        source = _snapshot_for_edit(project_id, req.expected_revision)
        source.blueprint.title = (req.title or "").strip() or f"{source.blueprint.title} · 副本"
        source.variants[source.active_variant] = source.blueprint.to_dict()
        copy = store.create_project(
            source.blueprint, variants=source.variants, active_variant=source.active_variant,
            engine_mode=source.engine_mode,
        )
        return {"project_id": copy.project_id, **get_project(copy.project_id)}

    @router.patch("/api/projects/{project_id}/tracks/{track_name}")
    def patch_track(project_id: str, track_name: str, req: TrackPatch) -> dict[str, Any]:
        project = _snapshot_for_edit(project_id, req.expected_revision)
        tracks = project.blueprint.tracks_mix
        idx = next((i for i, track in enumerate(tracks) if track.name == track_name), None)
        if idx is None:
            raise HTTPException(404, "未找到音轨")
        patch = req.model_dump(exclude_none=True, exclude={"expected_revision"})
        if not patch:
            raise HTTPException(422, "请指定要修改的音轨参数")
        tracks[idx] = TrackMixSpec.from_dict({**tracks[idx].to_dict(), **patch})
        _reset_repair_after_manual_edit(project, model_router)
        _save_project_checked(store, project, summary=f"调整音轨 {track_name}")
        return get_project(project_id)

    @router.patch("/api/projects/{project_id}/sections/{sec_id}")
    def patch_section(project_id: str, sec_id: str, req: SectionPatch) -> dict[str, Any]:
        project = _snapshot_for_edit(project_id, req.expected_revision)
        bp = project.blueprint
        previous = list(bp.sections)
        idx = next((i for i, sec in enumerate(previous) if sec.id == sec_id), None)
        if idx is None:
            raise HTTPException(404, "未找到段落")
        patch = req.model_dump(exclude_none=True, exclude={"expected_revision"})
        if not patch:
            raise HTTPException(422, "请指定要修改的段落参数")
        unlock = {sec_id} if patch == {"locked": False} else set()
        if previous[idx].locked and not unlock and patch != {"locked": True}:
            raise HTTPException(409, "请先单独解锁该段落")
        data = previous[idx].to_dict()
        for field in ("drum_grid", "drum_fill_grid", "track_notes"):
            if field in patch:
                if field != "track_notes" and any(len(v) != bp.beats_per_bar() * 4 for v in patch[field].values()):
                    raise HTTPException(422, "鼓机步数与拍号不符")
                patch[field] = {**data[field], **patch[field]}
        try:
            bp.sections[idx] = SectionSpec.from_dict({**data, **patch}, strict=True)
        except (KeyError, TypeError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc
        _assert_locked_sections_intact(previous, bp.sections, project_id=project_id, allow_unlock_ids=unlock)
        _refresh_variant_originality(store, bp, project.active_variant)
        _reset_repair_after_manual_edit(project, model_router)
        _save_project_checked(store, project, allow_unlock_ids=unlock, summary=f"编辑段落 {sec_id}")
        return get_project(project_id)

    return get_project, _snapshot_for_edit
