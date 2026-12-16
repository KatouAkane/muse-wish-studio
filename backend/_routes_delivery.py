"""Co-producer handoff, job queue, audio publication, and committed artifact delivery."""

from __future__ import annotations

import io
import json
import mimetypes
import os
import threading
import urllib.parse
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from studio_core.audio import AudioEngineRouter
from studio_core.audio_qa_gate import compute_blueprint_hash
from studio_core.dry_ownership import MAX_INDEX_BYTES, require_legacy_index
from studio_core.export import QAEvaluationError, verify_render_credential
from studio_core.export.export_suite import prepare_owned_release_source
from studio_core import job_progress
from studio_core.lyric_style_linter import lint_lyrics_lines
from studio_core.model_router import MultiModelRouter
from studio_core.models import SectionSpec, SongProject, WishBlueprint
from studio_core.prosody_guard import evaluate_and_align_section
from studio_core.providers import PlusCoProducerBridge
from studio_core.safe_fs import open_session_file
from studio_core.wish_composer import build_smooth_chord_voicing
from ._jobs import JobQueue
from ._project_transactions import read_project
from .project_store import (
    ProjectStore,
    export_commit_updates,
    RevisionConflictError,
    evaluate_release_qualification,
)
from ._api_models import PlusBridgeRequest, RenderRequest, ExportRequest
from ._api_helpers import (
    _artifact_url,
    _project_view_payload,
    _load_project_or_404,
    _assert_locked_sections_intact,
    _reset_repair_after_manual_edit,
    _save_project_checked,
    _parse_artifact_range,
    _resolve_committed_source_dir,
)


def register_delivery_routes(
    router: APIRouter, store: ProjectStore, model_router: MultiModelRouter,
    audio_router: AudioEngineRouter, dsp_thread_sem: threading.Semaphore,
    get_jobs: Callable[[], JobQueue],
    _render_and_attach: Callable[..., tuple[dict[str, Any], dict[str, Any], SongProject]],
    export_project_bundle: Callable[..., dict[str, Any]],
) -> None:
    # ------------------------------------------------------------------
    # Zero-API-Fee ChatGPT Plus Co-Producer Bridge
    # ------------------------------------------------------------------

    @router.post("/api/projects/{project_id}/plus-bridge")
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
                prosody_reports[sec.id] = evaluate_and_align_section(sec, language_mode=bp.language_mode,
                                                                    time_sig=bp.time_sig)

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

    @router.post("/api/projects/{project_id}/jobs/render", status_code=202)
    def queue_render(project_id: str, req: RenderRequest) -> dict[str, Any]:
        snapshot = _load_project_or_404(store, project_id)
        return get_jobs().submit(project_id, lambda: _render_project(snapshot, req))

    @router.post("/api/projects/{project_id}/jobs/export", status_code=202)
    def queue_export(project_id: str, req: ExportRequest) -> dict[str, Any]:
        snapshot = _load_project_or_404(store, project_id)
        return get_jobs().submit(project_id, lambda: _export_project(snapshot, req))

    @router.get("/api/jobs/{job_id}")
    def get_job(job_id: str) -> dict[str, Any]:
        return get_jobs().get(job_id).snapshot()

    @router.get("/api/jobs/{job_id}/events")
    async def job_events(job_id: str) -> StreamingResponse:
        return get_jobs().get(job_id).events()

    @router.post("/api/jobs/{job_id}/cancel")
    def cancel_job(job_id: str) -> dict[str, Any]:
        return get_jobs().get(job_id).cancel()

    @router.post("/api/projects/{project_id}/render")
    def render_project(project_id: str, req: RenderRequest) -> dict[str, Any]:
        return _render_project(_load_project_or_404(store, project_id), req)

    def _render_project(proj: SongProject, req: RenderRequest) -> dict[str, Any]:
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
                    repaint_section_id=req.repaint_section_id,
                    voice_id=req.voice_id,
                    auto_split_stems=req.auto_split_stems,
                    remix_revision=req.remix_revision,
                )
        except RevisionConflictError:
            raise
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        proj_dict, urls, rel_status = _project_view_payload(store, proj, committed=True)
        return {
            "project_id": proj.project_id,
            "render_result": render_res,
            "qa_report": qa_dict,
            "artifact_urls": urls,
            "release_status": rel_status,
            "project": proj_dict,
        }

    @router.post("/api/projects/{project_id}/export")
    def export_project(project_id: str, req: ExportRequest) -> dict[str, Any]:
        return _export_project(_load_project_or_404(store, project_id), req)

    def _export_project(proj: SongProject, req: ExportRequest) -> dict[str, Any]:
        job_progress.report(0.02, "正在校验音频来源")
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

        try:
            owned_source = prepare_owned_release_source(store, proj)
        except (OSError, ValueError, RevisionConflictError):
            raise HTTPException(status_code=409, detail="发行干轨来源校验未通过") from None
        if owned_source is not None and verified_src_dir is None:
            raise HTTPException(status_code=409, detail="发行母带校验未通过，请先按原采样率重混")
        owned_kwargs = {"owned_source": owned_source} if owned_source is not None else {}
        if verified_src_dir is None and (audio_cred or {}).get("performance"):
            raise HTTPException(409,"实录母带校验未通过，请先按原采样率重混")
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

        job_progress.report(0.04, "准备发行文件")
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
                        **owned_kwargs,
                    )
                except (OSError, ValueError):
                    if owned_source is None:
                        raise
                    raise HTTPException(status_code=409, detail="发行音源已变化，请重新核对") from None
                except QAEvaluationError as qa_exc:
                    job_progress.begin_publication()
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
            job_progress.begin_publication()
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
            export_res["musicxml_path"] = str(final_gen_dir / "score.musicxml")
            export_res["lrc_path"] = str(final_gen_dir / "lyrics.lrc")
            export_res["provenance_json"] = str(final_gen_dir / "COMMERCIAL_PROVENANCE.json")
            export_res["lead_sheet_html"] = str(final_gen_dir / "lead_sheet.html")
            export_res["lead_sheet_svg"] = str(final_gen_dir / "lead_sheet.svg")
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


def register_artifact_routes(router: APIRouter, store: ProjectStore) -> None:
    @router.get("/api/projects/{project_id}/files/{file_path:path}")
    def serve_project_file(project_id: str, file_path: str, request: Request) -> StreamingResponse:
        target = Path(file_path)
        if target.is_absolute() or target.drive or not target.parts or any(part.startswith(".") for part in target.parts):
            raise HTTPException(status_code=400, detail="Invalid artifact path")
        norm_rel = target.as_posix()
        snapshot_size = None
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
                    for artifact_key, art_rel in (proj.artifacts or {}).items():
                        if artifact_key == "master_compare_wav" and norm_rel != art_rel:
                            continue
                        art_parts = str(art_rel).strip("/").split("/")
                        if len(art_parts) >= 2 and art_parts[1].startswith("gen_"):
                            committed_prefixes.add(f"{art_parts[0]}/{art_parts[1]}")
                    if gen_prefix not in committed_prefixes:
                        raise HTTPException(
                            status_code=404,
                            detail=f"Artifact '{norm_rel}' belongs to an uncommitted or superseded generation.",
                        )

                # 3. A versioned dry tree is private even when its wet
                # generation is committed. Only a healthy legacy index
                # admits legacy dry downloads. Explicit Flow handoff has its
                # own pinned and digest-verified vocal projection.
                lower = tuple(part.casefold() for part in rel_parts)
                if (len(lower) >= 4 and lower[0] == "audio" and lower[1].startswith("gen_")
                    and lower[2] == "dry"):
                    active = (proj.render_manifests or {}).get("audio") or {}
                    declared = {str(active.get(key, "")).casefold()
                                for key in ("generation_id", "dry_generation")}
                    exact_index = lower[3:] == ("index.json",)
                    try:
                        if "dry_owner_schema" in active and lower[1] in declared:
                            raise ValueError("Internal dry generation")
                        with directory.directory(tuple(rel_parts[:3])) as dry:
                            index_name = rel_parts[3] if exact_index else "index.json"
                            with open_session_file(dry, index_name, max_bytes=MAX_INDEX_BYTES) as stream:
                                raw = stream.read(MAX_INDEX_BYTES + 1)
                        if not 0 < len(raw) <= MAX_INDEX_BYTES:
                            raise ValueError("Unverifiable dry index")
                        meta = json.loads(raw)
                        if not isinstance(meta, dict) or not isinstance(meta.get("files"), dict):
                            raise ValueError("Unverifiable dry index")
                        require_legacy_index(meta)
                    except (OSError, ValueError, TypeError, RecursionError):
                        raise HTTPException(status_code=404, detail="Artifact not found.") from None
                    if exact_index:
                        # Range operates on the same verified legacy bytes.
                        snapshot_size, fh = len(raw), io.BytesIO(raw)
                    else:
                        fh = open_session_file(directory, norm_rel)
                else:
                    fh = open_session_file(directory, norm_rel)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=f"Artifact '{file_path}' not found.") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        try:
            file_size = snapshot_size if snapshot_size is not None else os.fstat(fh.fileno()).st_size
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
