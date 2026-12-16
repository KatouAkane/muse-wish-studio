"""Wish, director, history, section re-wish, and pattern composition."""

from __future__ import annotations

import json
import threading
import uuid
from collections.abc import Callable
from typing import Any
from fastapi import APIRouter, HTTPException
from studio_core.audio import AudioEngineRouter
from studio_core.audio_qa_gate import compute_blueprint_hash, evaluate_g4_prosody_and_lyrics
from studio_core.live_director import LiveCoPilotHub, apply_director_action
from studio_core.lyric_style_linter import lint_lyrics_lines
from studio_core.model_router import MultiModelRouter
from studio_core.models import SectionSpec, SongProject, StyleDNA, WishBlueprint
from studio_core.pack_loader import PackRegistry
from studio_core.prosody_guard import auto_fix_section_prosody, evaluate_and_align_section
from studio_core.style_learner import check_melody_originality
from studio_core.wish_composer import (
    apply_local_rewish,
    compose_wish_blueprint,
    generate_wish_variants,
    musepattern_to_notes,
    notes_to_musepattern,
    reroll_single_track,
    transpose_note_name,
)
from ._project_transactions import history_stack, read_checkpoint, read_project
from .project_store import ProjectExistsError, ProjectStore, RevisionConflictError
from ._api_models import (
    WishRequest,
    LocalRewishRequest,
    RerollTrackRequest,
    ProsodyFixRequest,
    PatternSyncRequest,
    DirectorCommandRequest,
)
from ._api_helpers import (
    _project_view_payload,
    _history_depths,
    _load_project_or_404,
    _assert_locked_sections_intact,
    _reset_repair_after_manual_edit,
    _refresh_variant_originality,
    _save_project_checked,
)


def register_composition_routes(
    router: APIRouter, store: ProjectStore, pack_reg: PackRegistry,
    model_router: MultiModelRouter, audio_router: AudioEngineRouter,
    copilot_hub: LiveCoPilotHub, dsp_thread_sem: threading.Semaphore,
    _resolve_active_project_id: Callable[[str], str],
    _snapshot_for_edit: Callable[[str, int | None], SongProject],
    _render_and_attach: Callable[..., tuple[dict[str, Any], dict[str, Any], SongProject]],
) -> None:
    # ------------------------------------------------------------------
    # Wish Composition, Local Re-Wish, Single-Track Reroll, Prosody & DSL
    # ------------------------------------------------------------------

    @router.post("/api/wish")
    def create_wish_project(req: WishRequest) -> dict[str, Any]:
        try:
            return _create_wish_project(req)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    def _create_wish_project(req: WishRequest) -> dict[str, Any]:
        style_dna: StyleDNA | None = None
        if req.style_dna_id:
            style_dna = store.get_persona(req.style_dna_id)
            if style_dna is None:
                raise HTTPException(status_code=404, detail=f"StyleDNA persona '{req.style_dna_id}' not found.")

        if req.generate_variants:
            variants = generate_wish_variants(
                wish_text=req.wish_text,
                time_sig=req.time_sig,
                lyrics_draft=req.lyrics_draft,
                use_byok_playwright=req.use_byok_playwright,
                bpm_override=req.bpm_override,
                key_override=req.key_override,
                genre_pack_id=req.genre_pack_id,
                language_mode=req.language_mode,
                vocal_gender=req.vocal_gender,
                mood_x=req.mood_x,
                mood_y=req.mood_y,
                game_loop_mode=req.game_loop_mode,
                style_dna=style_dna,
                packs_dir=str(pack_reg.packs_dir),
                form_preset=req.form_preset,
                target_duration_seconds=req.target_duration_seconds,
            )
            if req.cover_strength is not None:
                for vbp in variants.values():
                    vbp.cover_strength = round(float(req.cover_strength), 2)
            primary_bp = variants["A"]
        else:
            primary_bp = compose_wish_blueprint(
                wish_text=req.wish_text,
                time_sig=req.time_sig,
                lyrics_draft=req.lyrics_draft,
                use_byok_playwright=req.use_byok_playwright,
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
                form_preset=req.form_preset,
                target_duration_seconds=req.target_duration_seconds,
            )
            if req.cover_strength is not None:
                primary_bp.cover_strength = round(float(req.cover_strength), 2)
            variants = {"A": primary_bp}

        if req.character_profile:
            from studio_core.character import profiles
            try:
                profile=profiles(json.dumps(req.character_profile).encode())[0]
                profile.pop("locked_ref_image",None)
                for variant in variants.values():
                    variant.provenance["character_profile"]=profile
            except ValueError as exc:
                raise HTTPException(400,str(exc)) from exc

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
        copilot_hub.update_ui_focus(project_id=proj.project_id, active_tab="structure")
        copilot_hub.publish(
            "wish_created",
            {
                "project_id": proj.project_id,
                "revision": proj.revision,
                "summary": f"新建工程《{proj.blueprint.title}》（{len(proj.blueprint.tracks_mix)} 轨 · {proj.blueprint.duration_seconds():.0f} 秒）",
                "focus_tab": "structure",
                "can_undo": False,
                "undo_depth": 0,
            },
        )
        return {
            "project_id": proj.project_id,
            "project": proj_dict,
            "artifact_urls": urls,
            "release_status": rel_status,
            "lyric_lint": lint_lyrics_lines(all_lines),
            "originality_check": originality_report,
            "render_result": render_res,
        }

    @router.post("/api/director")
    def execute_director_command(req: DirectorCommandRequest) -> dict[str, Any]:
        target_pid = _resolve_active_project_id(req.project_id)
        proj = _load_project_or_404(store, target_pid)
        persisted_sections = [SectionSpec.from_dict(s.to_dict(), strict=False) for s in proj.blueprint.sections]

        action_items: list[dict[str, Any]] = []
        if req.actions:
            action_items.extend(req.actions)
        elif req.action:
            action_items.append(req.model_dump(exclude_none=True))
        else:
            raise HTTPException(status_code=400, detail="Either `action` or `actions` must be provided.")

        working_bp = WishBlueprint.from_dict(proj.blueprint.to_dict())
        reports: list[dict[str, Any]] = []
        any_modified = False

        try:
            for item in action_items:
                working_bp, rep = apply_director_action(
                    working_bp,
                    item,
                    packs_dir=str(pack_reg.packs_dir),
                )
                reports.append(rep)
                if rep.get("modified"):
                    any_modified = True
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        last_rep = reports[-1] if reports else {}
        summary = req.summary or "；".join(r.get("summary", "") for r in reports if r.get("summary")) or "已完成导演编曲修改"

        render_res: dict[str, Any] | None = None
        if any_modified:
            _assert_locked_sections_intact(persisted_sections, working_bp.sections, project_id=target_pid)
            proj.blueprint = working_bp
            _refresh_variant_originality(store, proj.blueprint, proj.active_variant)
            _reset_repair_after_manual_edit(proj, model_router)
            _save_project_checked(store, proj, expected_revision=req.expected_revision, summary=summary)

            if req.auto_render:
                with dsp_thread_sem:
                    render_res, _, proj = _render_and_attach(
                        store=store,
                        audio_router=audio_router,
                        project=proj,
                        engine_mode=proj.engine_mode,
                        sample_rate=req.sample_rate,
                        prefer_edge_tts=False,
                        fallback_to_whitebox=True,
                        run_qa=True,
                    )

        undo_depth = len(history_stack(proj, "undo"))
        evt = copilot_hub.publish(
            "copilot_action",
            {
                "source": req.source,
                "project_id": proj.project_id,
                "revision": proj.revision,
                "modified": any_modified,
                "summary": summary,
                "focus_tab": last_rep.get("focus_tab") or req.focus_tab or "structure",
                "highlight_section_id": last_rep.get("highlight_section_id") or "",
                "highlight_track": last_rep.get("highlight_track") or "",
                "auto_audition": bool(req.auto_audition and last_rep.get("auto_audition", True)),
                "can_undo": undo_depth > 0,
                "undo_depth": undo_depth,
            },
        )
        proj_dict, urls, rel_status = _project_view_payload(store, proj)
        return {
            "project_id": proj.project_id,
            "modified": any_modified,
            "summary": summary,
            "reports": reports,
            "undo_depth": undo_depth,
            "live_event": evt,
            "render_result": render_res,
            "project": proj_dict,
            "artifact_urls": urls,
            "release_status": rel_status,
        }

    @router.post("/api/projects/{project_id}/undo")
    def undo_last_copilot_edit(project_id: str, expected_revision: int | None = None) -> dict[str, Any]:
        return _restore_checkpoint(project_id, expected_revision, "undo")

    @router.post("/api/projects/{project_id}/redo")
    def redo_last_edit(project_id: str, expected_revision: int | None = None) -> dict[str, Any]:
        return _restore_checkpoint(project_id, expected_revision, "redo")

    def _restore_checkpoint(project_id: str, expected_revision: int | None, direction: str) -> dict[str, Any]:
        target_pid = _resolve_active_project_id(project_id)
        try:
            with store.project_session(target_pid, stable=True) as directory:
                proj = read_project(directory)
                if expected_revision is not None and expected_revision != proj.revision:
                    raise RevisionConflictError(target_pid, expected_revision, proj.revision)
                snap = read_checkpoint(directory, proj, direction)
            restored_bp = WishBlueprint.from_dict(snap["blueprint"], strict=True)
        except FileNotFoundError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        target_variant = snap["active_variant"]
        old_sections = (proj.blueprint.sections if target_variant == proj.active_variant
                        else WishBlueprint.from_dict(proj.variants[target_variant]).sections)
        persisted_locked_ids = {s.id for s in old_sections if s.locked}
        _assert_locked_sections_intact(
            old_sections, restored_bp.sections, project_id=target_pid, allow_unlock_ids=persisted_locked_ids,
        )
        proj.blueprint = restored_bp
        proj.active_variant = target_variant
        proj.engine_mode = str(snap.get("engine_mode", proj.engine_mode))
        _refresh_variant_originality(store, proj.blueprint, proj.active_variant)
        _reset_repair_after_manual_edit(proj, model_router)
        _save_project_checked(
            store,
            proj,
            expected_revision=expected_revision,
            allow_unlock_ids=persisted_locked_ids,
            history_action=direction,
        )

        depths = _history_depths(proj)
        summary = ("已撤回" if direction == "undo" else "已重做") + " " + snap["summary"]
        evt = copilot_hub.publish(
            f"copilot_{direction}",
            {
                "source": direction,
                "project_id": proj.project_id,
                "revision": proj.revision,
                "modified": True,
                "summary": summary,
                "focus_tab": "structure",
                "can_undo": depths["undo_depth"] > 0,
                **depths,
                "auto_audition": False,
            },
        )
        proj_dict, urls, rel_status = _project_view_payload(store, proj)
        return {
            "project_id": proj.project_id,
            "undone_summary" if direction == "undo" else "redone_summary": summary,
            "summary": summary,
            **depths,
            "live_event": evt,
            "project": proj_dict,
            "artifact_urls": urls,
            "release_status": rel_status,
        }

    @router.post("/api/projects/{project_id}/rewish")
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
            _save_project_checked(store, proj, expected_revision=req.expected_revision,
                                  summary=f"局部再许愿 {req.target_section_id}")
            copilot_hub.publish(
                "copilot_action",
                {
                    "source": req.repair_source,
                    "project_id": proj.project_id,
                    "revision": proj.revision,
                    "modified": True,
                    "summary": f"已重塑段落 {req.target_section_id}：{req.rewish_instruction[:28]}",
                    "focus_tab": "structure",
                    "highlight_section_id": req.target_section_id,
                    "auto_audition": True,
                    "can_undo": bool(history_stack(proj, "undo")),
                    **_history_depths(proj),
                },
            )

        proj_dict, _, _ = _project_view_payload(store, proj)
        return {
            "project_id": proj.project_id,
            "rewish_report": report,
            "repair_state": proj.repair_state,
            "project": proj_dict,
        }

    @router.post("/api/projects/{project_id}/reroll-track")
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
        _save_project_checked(store, proj, expected_revision=req.expected_revision, summary=f"重抽音轨 {req.track_name}")
        proj_dict, _, _ = _project_view_payload(store, proj)
        return {
            "project_id": proj.project_id,
            "rerolled_track": req.track_name,
            "section_id": req.section_id,
            "seed_salt": salt,
            "repair_state": proj.repair_state,
            "project": proj_dict,
        }

    @router.post("/api/projects/{project_id}/prosody-fix")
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
                        reports[sec.id] = evaluate_and_align_section(sec_copy, language_mode=bp.language_mode,
                                                                    time_sig=bp.time_sig)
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
                    reports[sec.id] = evaluate_and_align_section(sec_copy, language_mode=bp.language_mode,
                                                                time_sig=bp.time_sig)
                continue
            if req.lyrics_lines is not None and (req.section_id is None or sec.id == req.section_id):
                sec.lyrics_lines = [ln.strip() for ln in req.lyrics_lines if ln.strip()]
                if req.rhyme_edit:
                    from studio_core.wish_inputs import fit_lyric_melody
                    from studio_core.prosody_guard import tokenize_multilingual_line
                    if lint_lyrics_lines(sec.lyrics_lines)["p0_count"]:
                        raise HTTPException(422,"换词后出现禁用套话")
                    count = sum(len(tokenize_multilingual_line(line,bp.language_mode.split("_")[0])) for line in sec.lyrics_lines)
                    if count != len(sec.lyric_tokens):
                        fit_lyric_melody(sec,bp.language_mode,transpose_note_name(bp.key_root,sec.key_offset_semitones),
                                         bp.scale_mode,bp.time_sig)
                any_mutated = True
            if not sec.lyrics_lines:
                continue
            rep = auto_fix_section_prosody(
                sec,
                key_root=transpose_note_name(bp.key_root, sec.key_offset_semitones),
                scale_mode=bp.scale_mode,
                language_mode=bp.language_mode,
                time_sig=bp.time_sig,
            )
            sec.pattern_dsl = notes_to_musepattern(
                sec.melody_notes,
                key_root=transpose_note_name(bp.key_root, sec.key_offset_semitones),
                scale_mode=bp.scale_mode,
                bars=sec.bars,
                time_sig=bp.time_sig,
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
            _save_project_checked(store, proj, expected_revision=req.expected_revision, summary="修复咬合")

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

    @router.post("/api/projects/{project_id}/pattern-sync")
    def sync_musepattern(project_id: str, req: PatternSyncRequest) -> dict[str, Any]:
        proj = _snapshot_for_edit(project_id, req.expected_revision)
        bp = proj.blueprint
        persisted_sections = [SectionSpec.from_dict(s.to_dict(), strict=False) for s in bp.sections]
        sec = next((s for s in bp.sections if s.id == req.section_id), None)
        if sec is None:
            raise HTTPException(status_code=404, detail=f"Section '{req.section_id}' not found.")
        if sec.locked and not req.preview:
            raise HTTPException(status_code=409, detail=f"Section '{req.section_id}' is locked.")

        track = "vocal" if req.track_name == "melody" else req.track_name
        if track != "vocal" and not any(t.name == track and t.role not in ("drums", "perc") for t in bp.tracks_mix):
            raise HTTPException(404, "未找到可编辑音符的音轨")
        field = {"vocal": "melody_notes", "bass": "bass_notes", "arp": "arp_notes"}.get(track)
        beats = bp.beats_per_bar()
        if track == "chords":
            current = [{"pitch": pitch, "beat": ch.get("bar", i) * beats, "duration": beats, "velocity": 90}
                       for i, ch in enumerate(sec.chords) for pitch in ch.get("midi_voicing", [])]
        elif field:
            current = getattr(sec, field)
        else:
            current = sec.track_notes.get(track, [])
        options = {"key_root": transpose_note_name(bp.key_root, sec.key_offset_semitones),
                   "scale_mode": bp.scale_mode, "time_sig": bp.time_sig}
        if req.direction == "dsl_to_notes":
            dsl = req.pattern_dsl
            if dsl is None:
                dsl = sec.pattern_dsl if track == "vocal" else notes_to_musepattern(current, bars=sec.bars, **options)
            notes = musepattern_to_notes(dsl, **options)
        else:
            notes = req.melody_notes if req.melody_notes is not None else current
            try:
                dsl = notes_to_musepattern(notes, bars=sec.bars, **options)
            except (TypeError, ValueError, OverflowError) as exc:
                raise HTTPException(422, f"音符参数无效 {exc}") from exc

        result = {"project_id": proj.project_id, "section_id": sec.id, "track_name": track,
                  "pattern_dsl": dsl, "melody_notes": notes}
        if req.preview:
            return result
        if field:
            setattr(sec, field, notes)
        elif track == "chords":
            voicings = [[] for _ in range(sec.bars)]
            try:
                for note in notes:
                    bar = int(float(note["beat"]) // beats)
                    if 0 <= bar < sec.bars:
                        voicings[bar].append(int(note["pitch"]))
            except (TypeError, KeyError, ValueError, OverflowError) as exc:
                raise HTTPException(422, "和弦音符需提供有效的 beat 与 pitch") from exc
            chords = {ch.get("bar", i): ch for i, ch in enumerate(sec.chords)}
            sec.chords = [{**chords.get(i, {"symbol": "C"}), "bar": i, "beat": i * beats, "duration": beats,
                           "midi_voicing": sorted(set(voicing))} for i, voicing in enumerate(voicings)]
        else:
            sec.track_notes[track] = notes
        if track == "vocal":
            sec.pattern_dsl = dsl
            if sec.lyrics_lines:
                evaluate_and_align_section(sec, language_mode=bp.language_mode, time_sig=bp.time_sig)
            _refresh_variant_originality(store, bp, proj.active_variant)
        _assert_locked_sections_intact(persisted_sections, bp.sections, project_id=project_id)
        # Manual pattern-sync edit resets auto-repair circuit breaker (P1-08)
        _reset_repair_after_manual_edit(proj, model_router)
        _save_project_checked(store, proj, expected_revision=req.expected_revision, summary=f"编辑简谱 {track}")
        proj_dict, _, _ = _project_view_payload(store, proj)
        return {
            **result,
            "repair_state": proj.repair_state,
            "project": proj_dict,
        }
