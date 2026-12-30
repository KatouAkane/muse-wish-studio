"""MuseWish Studio Command-Line Interface (100% MIT Clean-Room).

Usage examples:
  python studio_cli.py serve --host 127.0.0.1 --port 8765
  python studio_cli.py wish "夏夜海风昭和 City Pop，便利店灯箱嗡鸣" --lang zh --render
  python studio_cli.py rewish <project_id> --section chorus_1 --instruction "副歌更燃并加入爵士色彩和弦"
  python studio_cli.py reroll-track <project_id> --track drums --section chorus_1
  python studio_cli.py learn-style ref1.wav ref2.mid --name "晚风都市风"
  python studio_cli.py qa <project_id> --export
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from backend._project_bridge import configure_parser as configure_project_bridge_parser

from backend.project_store import (
    DEFAULT_PROJECTS_DIR,
    DEFAULT_WORKSPACE_ROOT,
    LockedSectionError,
    ProjectExistsError,
    ProjectStore,
    export_commit_updates,
    render_commit_updates,
    RevisionConflictError,
    validate_section_locks_invariance,
)
from studio_core.audio import DEFAULT_SAMPLE_RATE, AudioEngineRouter
from studio_core.audio_qa_gate import compute_blueprint_hash, run_audio_qa_gate
from studio_core.export import (
    QAEvaluationError,
    build_render_credential,
    export_project_bundle,
    verify_render_credential,
)
from studio_core.export.export_suite import prepare_owned_release_source
from studio_core.live_director import apply_director_action
from studio_core.lyric_style_linter import lint_lyrics_lines
from studio_core.model_router import MultiModelRouter
from studio_core.models import TIME_SIGNATURES, SectionSpec, SongProject, StyleDNA
from studio_core.pack_loader import DEFAULT_PACKS_DIR, validate_pack_files
from studio_core.style_learner import (
    aggregate_artist_persona,
    check_melody_originality,
    extract_style_dna_from_midi,
    extract_style_dna_from_wav,
)
from studio_core.wish_composer import (
    apply_local_rewish,
    compose_wish_blueprint,
    generate_wish_variants,
    reroll_single_track,
)


def _configure_stdio_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _emit(payload: dict[str, Any], as_json: bool, human_lines: list[str]) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for line in human_lines:
            print(line)


def _resolve_committed_audio_dir(store: ProjectStore, project: SongProject) -> Path | None:
    cred = project.render_manifests.get("audio")
    if isinstance(cred, dict) and cred.get("generation_dir"):
        try:
            cand = store.resolve_artifact_path(project.project_id, str(cred["generation_dir"]))
            if cand.is_dir():
                return cand
        except ValueError:
            return None
    try:
        legacy = store._safe_subdir(project.project_id, "audio", create=False)
        return legacy if legacy.is_dir() else None
    except (FileNotFoundError, ValueError):
        return None


def _render_project_local(
    store: ProjectStore,
    project: SongProject,
    engine_mode: str | None = None,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
) -> tuple[dict[str, Any], dict[str, Any], SongProject]:
    router = AudioEngineRouter(workspace_root=DEFAULT_WORKSPACE_ROOT)
    engine_mode = engine_mode or project.engine_mode or "symbolic_whitebox"
    if engine_mode != "symbolic_whitebox":
        # The sidebar must commit the same verified dry generation as Web DAW.
        from backend.app import _render_and_attach
        return _render_and_attach(store,router,project,engine_mode,sample_rate,False,False,True)
    bp_hash = compute_blueprint_hash(project.blueprint)
    base_rev = int(project.revision)
    active_variant = project.active_variant or "A"

    with store.prepared_stage(project, "audio") as stage:
        stage_dir, final_gen_dir, gen_id = stage.path, stage.final, stage.generation
        gen_rel_dir = f"audio/{gen_id}"
        render_res = router.render_project_audio(
            blueprint=project.blueprint,
            output_dir=stage_dir,
            engine_mode=engine_mode,
            sample_rate=sample_rate,
            prefer_edge_tts=False,
            fallback_to_whitebox=True,
        )
        actual_engine = str(render_res.get("engine", engine_mode))
        audio_cred = build_render_credential(
            blueprint=project.blueprint,
            audio_dir=stage_dir,
            engine_mode=actual_engine,
            requested_engine=engine_mode,
            sample_rate=int(render_res.get("sample_rate", sample_rate)),
            scope="audio",
            generation_id=gen_id,
            active_variant=active_variant,
            provenance=render_res,
        )
        audio_cred["generation_dir"] = gen_rel_dir
        audio_cred["source_revision"] = base_rev
        if render_res.get("dry_digest"):
            audio_cred.update(dry_digest=render_res["dry_digest"],
                              dry_generation=render_res.get("dry_generation") or gen_id)

        qa = run_audio_qa_gate(project.blueprint, render_res["master_wav"], sample_rate=int(audio_cred["sample_rate"]))
        qa_dict = qa.to_dict()

        updates = render_commit_updates(render_res, audio_cred, gen_rel_dir, actual_engine, qa_dict)
        committed = store.commit_artifacts(project, expected_blueprint_hash=bp_hash, stage=stage, updates=updates)
        audio_cred = committed.render_manifests["audio"]
        render_res["generation_id"] = gen_id
        render_res["master_wav"] = str(final_gen_dir / "master.wav")
        render_res["stem_wavs"] = {
            k: str(final_gen_dir / "stems" / f"{k}.wav") for k in render_res.get("stem_wavs", {}).keys()
        }
        render_res["game_layer_wavs"] = {
            k: str(final_gen_dir / "game_layers" / f"{k}.wav") for k in render_res.get("game_layer_wavs", {}).keys()
        }
        render_res["render_credential"] = audio_cred
        return render_res, qa_dict, committed


def _export_project_local(
    store: ProjectStore,
    project: SongProject,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    *,
    owned_source=None,
) -> tuple[dict[str, Any], SongProject]:
    bp_hash = compute_blueprint_hash(project.blueprint)
    base_rev = int(project.revision)
    active_variant = project.active_variant or "A"

    src_audio_dir = _resolve_committed_audio_dir(store, project)
    src_audio_cred = project.render_manifests.get("audio")
    if owned_source is None:
        owned_source = prepare_owned_release_source(store, project)
    if owned_source is not None and src_audio_dir is None:
        raise ValueError("Verified audio source is unavailable for release")
    owned_kwargs = {"owned_source": owned_source} if owned_source is not None else {}
    with store.prepared_stage(project, "export") as stage:
        stage_dir, final_gen_dir, gen_id = stage.path, stage.final, stage.generation
        gen_rel_dir = f"export/{gen_id}"
        try:
            export_res = export_project_bundle(
                blueprint=project.blueprint,
                export_dir=stage_dir,
                source_audio_dir=src_audio_dir,
                sample_rate=sample_rate,
                create_zip=True,
                engine_mode=project.engine_mode,
                source_render_credential=src_audio_cred,
                publish_in_place=False,
                active_variant=active_variant,
                generation_id=gen_id,
                **owned_kwargs,
            )
        except QAEvaluationError as qa_exc:
            store.revoke_release_qualification(
                project,
                expected_blueprint_hash=bp_hash,
                reason=f"qa_exception: {qa_exc}",
                lease=stage.lease,
            )
            raise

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
        committed = store.commit_artifacts(project, expected_blueprint_hash=bp_hash, stage=stage, updates=updates)
        exp_cred = committed.render_manifests["export"]

        export_res["export_dir"] = str(final_gen_dir)
        export_res["generation_id"] = gen_id
        export_res["master_wav"] = str(final_gen_dir / "master.wav")
        export_res["midi_path"] = str(final_gen_dir / "song.mid")
        export_res["musicxml_path"] = str(final_gen_dir / "score.musicxml")
        export_res["lrc_path"] = str(final_gen_dir / "lyrics.lrc")
        export_res["provenance_json"] = str(final_gen_dir / "COMMERCIAL_PROVENANCE.json")
        export_res["lead_sheet_html"] = str(final_gen_dir / "lead_sheet.html")
        export_res["lyric_card_html"] = str(final_gen_dir / "lyric_card.html")
        export_res["blueprint_json"] = str(final_gen_dir / "blueprint.json")
        export_res["prompt_tags_txt"] = str(final_gen_dir / "prompt_tags.txt")
        export_res["qa_report_json"] = str(final_gen_dir / "qa_report.json")
        export_res["render_manifest_json"] = str(final_gen_dir / "render_manifest.json")
        export_res["bundle_zip"] = str(final_gen_dir / zip_name) if has_release_zip else ""
        export_res["render_credential"] = exp_cred
        return export_res, committed


def _cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    from backend.app import create_app

    app = create_app(
        workspace_root=DEFAULT_WORKSPACE_ROOT,
        projects_dir=args.projects_dir,
        packs_dir=args.packs_dir,
    )
    if args.reload:
        uvicorn.run("backend.app:app", host=args.host, port=args.port, reload=True)
    else:
        uvicorn.run(app, host=args.host, port=args.port, reload=False)
    return 0


def _cmd_validate_pack(args: argparse.Namespace) -> int:
    source = Path(args.packs_dir or DEFAULT_PACKS_DIR)
    target = args.path or args.pack
    if target:
        source = Path(target) if Path(target).exists() or target.endswith(".json") else source / f"{target}.musepack.json"
    report = validate_pack_files(source)
    lines = [f"{row['file']}  " + ("OK" if row["passed"] else " / ".join(row["errors"])) for row in report["packs"]]
    _emit(report, args.json, lines or [f"未找到曲风包 {source}"])
    return 0 if report["passed"] else 2


def _cmd_wish(args: argparse.Namespace) -> int:
    store = ProjectStore(args.projects_dir)
    packs_dir = args.packs_dir or str(DEFAULT_WORKSPACE_ROOT / "packs")
    style_dna: StyleDNA | None = None
    if args.style_dna:
        style_dna = store.get_persona(args.style_dna)
        if style_dna is None:
            print(f"[ERROR] StyleDNA persona '{args.style_dna}' not found.", file=sys.stderr)
            return 2

    if args.no_variants:
        primary_bp = compose_wish_blueprint(
            wish_text=args.wish_text,
            genre_pack_id=args.pack,
            language_mode=args.lang,
            vocal_gender=args.vocal,
            mood_x=args.mood_x,
            mood_y=args.mood_y,
            bpm_override=args.bpm,
            key_override=args.key,
            game_loop_mode=args.game_loop,
            variant_key="A",
            style_dna=style_dna,
            packs_dir=packs_dir,
            form_preset=args.form,
            target_duration_seconds=args.duration,
            time_sig=args.time_sig,
            lyrics_draft=args.lyrics_draft,
        )
        variants = {"A": primary_bp}
    else:
        variants = generate_wish_variants(
            wish_text=args.wish_text,
            genre_pack_id=args.pack,
            language_mode=args.lang,
            vocal_gender=args.vocal,
            mood_x=args.mood_x,
            mood_y=args.mood_y,
            game_loop_mode=args.game_loop,
            style_dna=style_dna,
            packs_dir=packs_dir,
            form_preset=args.form,
            target_duration_seconds=args.duration,
            time_sig=args.time_sig,
            lyrics_draft=args.lyrics_draft,
            bpm_override=args.bpm,
            key_override=args.key,
        )
        primary_bp = variants["A"]

    orig_report = None
    if style_dna is not None:
        v_reports: dict[str, dict[str, Any]] = {}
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
            v_reports[vkey] = enriched
            if vrep.get("status") == "collision":
                collision_variants.append(vkey)
        primary_orig = v_reports.get("A", next(iter(v_reports.values())))
        overall_status = (
            "collision"
            if collision_variants
            else ("passed" if any(r.get("status") == "passed" for r in v_reports.values()) else "insufficient_evidence")
        )
        orig_report = {
            **primary_orig,
            "overall_status": overall_status,
            "collision_variants": collision_variants,
            "variants": v_reports,
        }

    try:
        proj = store.create_project(
            blueprint=primary_bp,
            variants=variants,
            active_variant="A",
            project_id=args.project_id,
        )
    except (ProjectExistsError, ValueError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    render_res = None
    qa_dict = None
    if args.render or args.export:
        render_res, qa_dict, proj = _render_project_local(store, proj, sample_rate=args.sample_rate)

    export_res = None
    if args.export:
        try:
            export_res, proj = _export_project_local(store, proj, sample_rate=args.sample_rate)
        except (RevisionConflictError, QAEvaluationError) as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 3

    all_lines = [ln for s in proj.blueprint.sections for ln in s.lyrics_lines]
    lint_res = lint_lyrics_lines(all_lines)
    payload = {
        "project_id": proj.project_id,
        "title": proj.blueprint.title,
        "genre_pack_id": proj.blueprint.genre_pack_id,
        "bpm": proj.blueprint.bpm,
        "key": f"{proj.blueprint.key_root} {proj.blueprint.scale_mode}",
        "language_mode": proj.blueprint.language_mode,
        "variants": list(proj.variants.keys()),
        "sections": [s.id for s in proj.blueprint.sections],
        "lyric_lint": lint_res,
        "originality_check": orig_report,
        "qa_report": qa_dict or proj.qa_report or None,
        "render_result": render_res,
        "export_result": export_res,
    }
    human = [
        f"[MuseWish] Created project: {proj.project_id}",
        f"  Title   : {proj.blueprint.title} ({proj.blueprint.genre_pack_id})",
        f"  Musical : {proj.blueprint.bpm} BPM | {proj.blueprint.key_root} {proj.blueprint.scale_mode} | lang={proj.blueprint.language_mode}",
        f"  Sections: {', '.join(s.id for s in proj.blueprint.sections)} | Variants: {', '.join(proj.variants.keys())}",
        f"  Linter  : score={lint_res['score']} passed={lint_res['passed']}",
    ]
    if qa_dict:
        human.append(f"  QA Gate : score={qa_dict['overall_score']} passed={qa_dict['passed']}")
    if export_res:
        human.append(f"  Bundle  : {export_res.get('bundle_zip')}")
    _emit(payload, args.json, human)
    return 0


def _cmd_rewish(args: argparse.Namespace) -> int:
    store = ProjectStore(args.projects_dir)
    model_router = MultiModelRouter()
    try:
        proj = store.load_project(args.project_id)
    except (FileNotFoundError, ValueError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    persisted_sections = [SectionSpec.from_dict(s.to_dict(), strict=False) for s in proj.blueprint.sections]
    new_lyrics = [x.strip() for x in args.lyrics.split("|") if x.strip()] if args.lyrics else None
    new_chords = [x.strip() for x in args.chords.split(",") if x.strip()] if args.chords else None
    try:
        updated_bp, report = apply_local_rewish(
            blueprint=proj.blueprint,
            target_section_id=args.section,
            rewish_instruction=args.instruction,
            new_lyrics_lines=new_lyrics,
            new_chord_symbols=new_chords,
            energy_delta=args.energy_delta,
            packs_dir=args.packs_dir or str(DEFAULT_WORKSPACE_ROOT / "packs"),
        )
    except ValueError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    if report.get("modified"):
        try:
            validate_section_locks_invariance(persisted_sections, updated_bp.sections, project_id=proj.project_id)
            proj.blueprint = updated_bp
            proj.repair_state = model_router.reset_repair_state_on_manual_edit(proj.repair_state)
            proj.retry_count = 0
            store.save_project(proj)
        except (RevisionConflictError, LockedSectionError, ValueError) as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 3

    render_res = None
    qa_dict = None
    if args.render and report.get("modified"):
        render_res, qa_dict, proj = _render_project_local(store, proj, sample_rate=args.sample_rate)

    payload = {
        "project_id": proj.project_id,
        "rewish_report": report,
        "qa_report": qa_dict,
        "render_result": render_res,
    }
    human = [
        f"[MuseWish] Local Re-Wish on {proj.project_id}::{args.section}",
        f"  Modified: {report.get('modified')}",
        f"  Detail  : {report.get('reason') or ('energy=' + str(report.get('new_energy')) + ' chords=' + str(report.get('chords')))}",
    ]
    _emit(payload, args.json, human)
    return 0


def _cmd_reroll_track(args: argparse.Namespace) -> int:
    store = ProjectStore(args.projects_dir)
    model_router = MultiModelRouter()
    try:
        proj = store.load_project(args.project_id)
    except (FileNotFoundError, ValueError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    persisted_sections = [SectionSpec.from_dict(s.to_dict(), strict=False) for s in proj.blueprint.sections]
    if args.section:
        target_sec = next((s for s in proj.blueprint.sections if s.id == args.section), None)
        if target_sec is None:
            print(f"[ERROR] Section '{args.section}' not found in project '{args.project_id}'.", file=sys.stderr)
            return 2
        if target_sec.locked:
            print(f"[ERROR] Section '{args.section}' is locked; unlock before rerolling.", file=sys.stderr)
            return 3

    salt = args.salt or f"reroll_{uuid.uuid4().hex[:8]}"
    updated_bp = reroll_single_track(
        blueprint=proj.blueprint,
        track_name=args.track,
        seed_salt=salt,
        section_id=args.section,
        packs_dir=args.packs_dir or str(DEFAULT_WORKSPACE_ROOT / "packs"),
    )
    try:
        validate_section_locks_invariance(persisted_sections, updated_bp.sections, project_id=proj.project_id)
        proj.blueprint = updated_bp
        proj.repair_state = model_router.reset_repair_state_on_manual_edit(proj.repair_state)
        proj.retry_count = 0
        store.save_project(proj)
    except (RevisionConflictError, LockedSectionError, ValueError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 3

    render_res = None
    qa_dict = None
    if args.render:
        render_res, qa_dict, proj = _render_project_local(store, proj, sample_rate=args.sample_rate)

    payload = {
        "project_id": proj.project_id,
        "rerolled_track": args.track,
        "section_id": args.section,
        "seed_salt": salt,
        "qa_report": qa_dict,
        "render_result": render_res,
    }
    human = [
        f"[MuseWish] Rerolled track '{args.track}' on {proj.project_id} (section={args.section or 'all_unlocked'}, salt={salt})",
    ]
    _emit(payload, args.json, human)
    return 0


def _cmd_learn_style(args: argparse.Namespace) -> int:
    store = ProjectStore(args.projects_dir)
    extracted: list[StyleDNA] = []
    for raw_path in args.files:
        p = Path(raw_path)
        if not p.is_file():
            print(f"[ERROR] Reference file not found: {p}", file=sys.stderr)
            return 2
        ext = p.suffix.lower()
        if ext in (".mid", ".midi"):
            extracted.append(extract_style_dna_from_midi(p, persona_name=args.name if len(args.files) == 1 else None))
        elif ext in (".wav", ".flac", ".ogg", ".aif", ".aiff"):
            extracted.append(extract_style_dna_from_wav(p, persona_name=args.name if len(args.files) == 1 else None))
        else:
            print(f"[ERROR] Unsupported file format '{ext}' for {p.name}. Expected .wav or .mid.", file=sys.stderr)
            return 2

    final_dna = (
        extracted[0]
        if len(extracted) == 1
        else aggregate_artist_persona(extracted, persona_name=args.name or f"Style Persona ({len(extracted)} tracks)")
    )
    saved = store.save_persona(final_dna)
    payload = {
        "style_dna": final_dna.to_dict(),
        "source_count": len(extracted),
        "saved_path": str(saved),
    }
    human = [
        f"[MuseWish] Learned StyleDNA: {final_dna.id} ({final_dna.name})",
        f"  BPM={final_dna.bpm} | Key={final_dna.key_root} {final_dna.scale_mode} | Saved={saved}",
        "",
        final_dna.pull_sheet_markdown,
    ]
    _emit(payload, args.json, human)
    return 0


def _cmd_qa(args: argparse.Namespace) -> int:
    store = ProjectStore(args.projects_dir)
    try:
        proj = store.load_project(args.project_id)
    except (FileNotFoundError, ValueError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

    owned_source = None
    if args.export:
        try:
            owned_source = prepare_owned_release_source(store, proj)
        except (OSError, ValueError, RevisionConflictError) as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 3
    if owned_source is not None:
        # An owned export runs the actual release QA with its verified dry vocal.
        # Do not run a prior wet-only audit or cold-render away the live take.
        try:
            export_res, proj = _export_project_local(store, proj, sample_rate=args.sample_rate,
                                                     owned_source=owned_source)
        except (OSError, ValueError, RevisionConflictError, QAEvaluationError) as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 3
        qa_dict = export_res["qa_report"]
    else:
        src_audio_dir = _resolve_committed_audio_dir(store, proj)
        bp_hash = compute_blueprint_hash(proj.blueprint)
        cred_ok = False
        if src_audio_dir is not None:
            cred_ok, _ = verify_render_credential(
                src_audio_dir,
                expected_blueprint_hash=bp_hash,
                expected_sample_rate=args.sample_rate,
                expected_engine_mode=proj.engine_mode,
                credential=proj.render_manifests.get("audio"),
                require_game_layers=bool(proj.blueprint.game_loop_mode),
            )
        needs_render = not cred_ok

        if needs_render:
            if args.no_render:
                print(f"[ERROR] Rendered master.wav missing or stale for '{proj.project_id}' and --no-render set.", file=sys.stderr)
                return 2
            _, qa_dict, proj = _render_project_local(store, proj, sample_rate=args.sample_rate)
        else:
            assert src_audio_dir is not None
            master_wav = src_audio_dir / "master.wav"
            qa = run_audio_qa_gate(proj.blueprint, master_wav, sample_rate=args.sample_rate)
            qa_dict = qa.to_dict()
            proj.qa_report = qa_dict
            store.save_project(proj)

        export_res = None
        if args.export:
            try:
                export_res, proj = _export_project_local(store, proj, sample_rate=args.sample_rate)
            except (OSError, ValueError, RevisionConflictError, QAEvaluationError) as exc:
                print(f"[ERROR] {exc}", file=sys.stderr)
                return 3

    payload = {
        "project_id": proj.project_id,
        "qa_report": qa_dict,
        "export_result": export_res,
    }
    human = [
        f"[MuseWish] 4-Gate QA Report for {proj.project_id}: passed={qa_dict['passed']} overall={qa_dict['overall_score']}/100",
    ]
    for gname, gval in qa_dict.get("gates", {}).items():
        human.append(f"  - {gname}: passed={gval.get('passed')} score={gval.get('score')} | {gval.get('summary')}")
    if export_res:
        human.append(f"  Export ZIP: {export_res.get('bundle_zip')}")
    _emit(payload, args.json, human)
    return 0 if qa_dict.get("passed") else 1


def _cmd_engines(args: argparse.Namespace) -> int:
    audio_router = AudioEngineRouter(workspace_root=DEFAULT_WORKSPACE_ROOT)
    model_router = MultiModelRouter()
    payload = {
        **audio_router.get_engines_status(),
        "model_routing": model_router.full_status_snapshot(),
    }
    human = [
        f"[MuseWish] Engines Status (active_default={payload['active_default']})",
        f"  Core 1 White-Box : ready={payload['core1_whitebox_ready']}",
        f"  Core 2 Local GPU : online={payload['core2_local_gpu_worker']['online']} ({payload['core2_local_gpu_worker']['base_url']})",
        f"  3p Pool Guard    : locked={payload['model_routing']['pool_health']['3p_guard_locked']}",
    ]
    _emit(payload, args.json, human)
    return 0


def _cmd_projects(args: argparse.Namespace) -> int:
    store = ProjectStore(args.projects_dir)
    items = store.list_projects()
    human = [f"[MuseWish] Saved projects ({len(items)}):"] + [
        f"  - {it['project_id']} | {it['title']} | {it['bpm']} BPM | {it['genre_pack_id']} | QA={it.get('qa_score')}"
        for it in items
    ]
    _emit({"projects": items}, args.json, human)
    return 0



def _cmd_director(args: argparse.Namespace) -> int:
    """Drives the live `:8765` Web DAW over HTTP+SSE (or offline ProjectStore fallback) from Left-Chat `agy`."""
    studio_url = (args.studio_url or os.environ.get("MUSEWISH_STUDIO_URL", "http://127.0.0.1:8765")).rstrip("/")
    using_default_store = args.projects_dir is None

    if args.action == "undo":
        if using_default_store:
            try:
                req = urllib.request.Request(
                    f"{studio_url}/api/projects/{args.project}/undo",
                    data=b"{}",
                    headers={"Content-Type": "application/json", "Connection": "close"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=15.0) as resp:
                    res = json.loads(resp.read().decode("utf-8"))
                    _emit(res, args.json, f"[Director Undo] {res.get('undone_summary')}")
                    return 0
            except Exception as exc:
                print(f"[ERROR] Live undo requires active :8765 Studio server ({exc}).", file=sys.stderr)
                return 1

    payload: dict[str, Any] = {
        "project_id": args.project,
        "action": "playwright" if args.theme or args.hook or args.rhyme else args.action,
        "auto_audition": not args.no_audition,
        "auto_render": bool(args.render),
        "sample_rate": int(args.sample_rate),
        "source": "agy_copilot",
    }
    for key, val in (
        ("themes", dict(t.split("=",1) for t in args.theme) if args.theme else None),
        ("rhyme",args.rhyme),
        ("hook",[int(n) for n in args.hook.split(",")] if args.hook else None),
        ("comping_style", args.comping_style),
        ("technique", args.technique),
        ("instruction", args.instruction),
        ("track_name", args.track),
        ("instrument", args.instrument),
        ("role", args.role),
        ("label", args.label),
        ("gain_db", args.gain_db),
        ("pan", args.pan),
        ("mute", True if args.mute else (False if args.unmute else None)),
        ("section_id", args.section),
        ("after_section_id", args.after_section),
        ("kind", args.kind),
        ("bars", args.bars),
        ("energy", args.energy),
        ("key_offset_semitones", args.key_offset),
        ("key_offset_delta", args.key_delta),
        ("direction", args.direction),
        ("form_preset", args.form),
        ("target_duration_seconds", args.duration),
        ("focus_tab", args.tab),
        ("summary", args.summary),
    ):
        if val is not None:
            payload[key] = val
    if args.lyrics is not None:
        payload["lyrics_lines"] = [x.strip() for x in args.lyrics.split("|") if x.strip()]
    if args.chords is not None:
        payload["chord_symbols"] = [x.strip() for x in args.chords.split(",") if x.strip()]

    if using_default_store:
        try:
            req = urllib.request.Request(
                f"{studio_url}/api/director",
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json", "Connection": "close"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=90.0) as resp:
                res = json.loads(resp.read().decode("utf-8"))
                _emit(
                    {
                        "mode": "live_sse_http",
                        "project_id": res["project_id"],
                        "modified": res["modified"],
                        "summary": res["summary"],
                        "undo_depth": res["undo_depth"],
                        "tracks_count": len(res["project"]["blueprint"]["tracks_mix"]),
                        "total_bars": res["project"]["blueprint"]["total_bars"],
                        "duration_seconds": res["project"]["blueprint"]["duration_seconds"],
                    },
                    args.json,
                    f"[Director Live :8765] {res['summary']} (project={res['project_id']}, undo_depth={res['undo_depth']})",
                )
                return 0
        except urllib.error.HTTPError as http_err:
            err_body = http_err.read().decode("utf-8", errors="replace")
            print(f"[ERROR] Director HTTP {http_err.code}: {err_body}", file=sys.stderr)
            return 1
        except Exception:
            pass

    store = ProjectStore(args.projects_dir)
    packs_dir = args.packs_dir or str(DEFAULT_WORKSPACE_ROOT / "packs")
    pid = args.project
    if pid.lower() == "active":
        listed = store.list_projects()
        if not listed:
            print("[ERROR] No saved projects found.", file=sys.stderr)
            return 2
        pid = str(listed[0]["project_id"])
    proj = store.get_project(pid)
    if proj is None:
        print(f"[ERROR] Project '{pid}' not found.", file=sys.stderr)
        return 2
    updated_bp, rep = apply_director_action(proj.blueprint, payload, packs_dir=packs_dir)
    if rep.get("modified"):
        proj.blueprint = updated_bp
        store.save_project(proj)
        if args.render:
            _render_project_local(store, proj, sample_rate=args.sample_rate)
    _emit(
        {
            "mode": "offline_store",
            "project_id": proj.project_id,
            "modified": rep.get("modified", False),
            "summary": rep.get("summary", ""),
            "tracks_count": len(proj.blueprint.tracks_mix),
            "total_bars": proj.blueprint.total_bars(),
            "duration_seconds": proj.blueprint.duration_seconds(),
        },
        args.json,
        f"[Director Offline] {rep.get('summary', '')} (project={proj.project_id})",
    )
    return 0


def _cmd_open_protocol(args: argparse.Namespace) -> int:
    from studio_core.character import read_character_slot
    from studio_core.export.open_protocols import export_cover, export_flow

    try:
        if args.command == "handoff-flow":
            draft = export_flow(ProjectStore(args.projects_dir), args.project_id,
                                args.flow_projects, args.slug)
            result = {"project_id": draft["project_id"], "quote_budget": draft["quote_budget"],
                      "project": args.slug + "/video_project.json"}
        elif args.command == "cover-recipe":
            name = export_cover(args.slot, args.file, args.out_dir, args.slug, args.index)
            result = {"recipe": name, "review_first": True}
        else:
            result = {"characters": read_character_slot(args.slot, args.file)}
    except (ValueError, OSError, RuntimeError, KeyError, TypeError, RecursionError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
    _emit(result, args.json, [json.dumps(result, ensure_ascii=False, indent=2)])
    return 0


def build_parser() -> argparse.ArgumentParser:
    root_common = argparse.ArgumentParser(add_help=False)
    root_common.add_argument("--projects-dir", default=None, help=f"Override projects directory (default: {DEFAULT_PROJECTS_DIR})")
    root_common.add_argument("--packs-dir", default=None, help="Override `.musepack.json` packs directory")
    root_common.add_argument("--json", action="store_true", default=False, help="Emit machine-readable JSON output")

    sub_common = argparse.ArgumentParser(add_help=False)
    sub_common.add_argument("--projects-dir", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    sub_common.add_argument("--packs-dir", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    sub_common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help=argparse.SUPPRESS)

    parser = argparse.ArgumentParser(
        prog="studio_cli.py",
        description="MuseWish Studio CLI — White-Box Trilingual AI Music Workbench (100% MIT).",
        parents=[root_common],
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", parents=[sub_common], help="Run FastAPI workbench server (default 127.0.0.1:8765)")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8765)
    p_serve.add_argument("--reload", action="store_true")
    p_serve.set_defaults(func=_cmd_serve)

    p_pack = sub.add_parser("validate-pack", parents=[sub_common], help="Validate a pack ID, file or directory (defaults to all packs)")
    p_pack.add_argument("path", nargs="?")
    p_pack.add_argument("--pack", help="Pack ID or file")
    p_pack.set_defaults(func=_cmd_validate_pack)

    p_wish = sub.add_parser("wish", parents=[sub_common], help="Compose a new song project from a natural-language wish")
    p_wish.add_argument("wish_text", help="Natural-language song wish")
    p_wish.add_argument("--pack", default=None, help="Explicit pack id (auto-inferred if omitted)")
    p_wish.add_argument("--lang", default="zh", choices=["zh", "ja", "en", "zh_en", "ja_en"])
    p_wish.add_argument("--vocal", default="female", choices=["female", "male", "instrumental"])
    p_wish.add_argument("--mood-x", type=float, default=0.62)
    p_wish.add_argument("--mood-y", type=float, default=0.58)
    p_wish.add_argument("--bpm", type=int, default=None)
    p_wish.add_argument("--time-sig", choices=TIME_SIGNATURES, default="4/4")
    p_wish.add_argument("--lyrics-draft", default="", help="Original multiline lyrics with optional [Verse]/[Chorus] headings")
    p_wish.add_argument("--key", default=None)
    p_wish.add_argument("--game-loop", action="store_true")
    p_wish.add_argument("--form", default=None, choices=["sketch_45s", "standard_3m15s", "epic_5m30s", "game_loop_64b"])
    p_wish.add_argument("--duration", type=float, default=None, help="Custom target duration in seconds (30..600)")
    p_wish.add_argument("--style-dna", default=None, help="Saved StyleDNA persona id")
    p_wish.add_argument("--no-variants", action="store_true")
    p_wish.add_argument("--project-id", default=None)
    p_wish.add_argument("--render", action="store_true")
    p_wish.add_argument("--export", action="store_true")
    p_wish.add_argument("--sample-rate", type=int, default=DEFAULT_SAMPLE_RATE)
    p_wish.set_defaults(func=_cmd_wish)

    p_rewish = sub.add_parser("rewish", parents=[sub_common], help="Apply localized Re-Wish to a single unlocked section")
    p_rewish.add_argument("project_id")
    p_rewish.add_argument("--section", required=True, help="Target section id (e.g. chorus_1)")
    p_rewish.add_argument("--instruction", required=True, help="Localized re-wish instruction")
    p_rewish.add_argument("--lyrics", default=None, help="Optional replacement lyrics separated by '|'")
    p_rewish.add_argument("--chords", default=None, help="Optional replacement chord symbols separated by ','")
    p_rewish.add_argument("--energy-delta", type=float, default=None)
    p_rewish.add_argument("--render", action="store_true")
    p_rewish.add_argument("--sample-rate", type=int, default=DEFAULT_SAMPLE_RATE)
    p_rewish.set_defaults(func=_cmd_rewish)

    p_reroll = sub.add_parser("reroll-track", parents=[sub_common], help="Reroll a single track while locking all other tracks")
    p_reroll.add_argument("project_id")
    p_reroll.add_argument("--track", required=True, help="Target track name (e.g. drums, bass, chords, vocal, arp, lead_solo, harmony, strings_pad)")
    p_reroll.add_argument("--section", default=None)
    p_reroll.add_argument("--salt", default=None)
    p_reroll.add_argument("--render", action="store_true")
    p_reroll.add_argument("--sample-rate", type=int, default=DEFAULT_SAMPLE_RATE)
    p_reroll.set_defaults(func=_cmd_reroll_track)

    p_learn = sub.add_parser("learn-style", parents=[sub_common], help="Extract StyleDNA & pull-sheet report from WAV/MIDI references")
    p_learn.add_argument("files", nargs="+", help="One or more .wav / .mid reference paths")
    p_learn.add_argument("--name", default=None, help="Optional StyleDNA persona name")
    p_learn.set_defaults(func=_cmd_learn_style)

    p_qa = sub.add_parser("qa", parents=[sub_common], help="Run 4-Gate deterministic Audio/Prosody QA audit on a project")
    p_qa.add_argument("project_id")
    p_qa.add_argument("--sample-rate", type=int, default=DEFAULT_SAMPLE_RATE)
    p_qa.add_argument("--no-render", action="store_true", help="Do not auto-render if master.wav is missing/stale")
    p_qa.add_argument("--export", action="store_true", help="Also export commercial release bundle after QA")
    p_qa.set_defaults(func=_cmd_qa)

    p_eng = sub.add_parser("engines", parents=[sub_common], help="Inspect 3-Core Audio Engine & Model Router status")
    p_eng.set_defaults(func=_cmd_engines)

    p_dir = sub.add_parser("director", parents=[sub_common], help="Live Left-Chat -> Right-DAW (:8765) Co-Pilot arrangement & mixer controller")
    p_dir.add_argument("--project", default="active", help="Project ID or 'active' (auto-targets the song open in :8765)")
    p_dir.add_argument("--theme",action="append",metavar="SECTION=IMAGE")
    p_dir.add_argument("--rhyme",help="韵部，例如 an、ang、ou、i")
    p_dir.add_argument("--hook",help="副歌音程，例如 2,2,-3,5")
    p_dir.add_argument("--comping-style")
    p_dir.add_argument("--technique")
    p_dir.add_argument("--instruction")
    p_dir.add_argument(
        "--action",
        default="performance",
        choices=[
            "performance",
            "playwright",
            "add_track",
            "remove_track",
            "mix_track",
            "set_instrument",
            "add_section",
            "duplicate_section",
            "remove_section",
            "move_section",
            "resize_section",
            "modulate_section",
            "change_form",
            "focus_ui",
            "undo",
        ],
    )
    p_dir.add_argument("--studio-url", default=None)
    p_dir.add_argument("--track", default=None, help="Track name")
    p_dir.add_argument("--instrument", default=None, help="Instrument ID from 54-patch catalog")
    p_dir.add_argument("--role", default=None, help="Track role (vocal|harmony|lead_solo|chords|rhythm|pad|bass|drums|perc|arp)")
    p_dir.add_argument("--label", default=None, help="Display label for track or section")
    p_dir.add_argument("--gain-db", type=float, default=None)
    p_dir.add_argument("--pan", type=float, default=None)
    p_dir.add_argument("--mute", action="store_true")
    p_dir.add_argument("--unmute", action="store_true")
    p_dir.add_argument("--section", default=None, help="Target section ID")
    p_dir.add_argument("--after-section", default=None, help="Insert new section after this section ID")
    p_dir.add_argument("--kind", default=None, help="Section kind (Intro|Verse|PreChorus|Chorus|Interlude|Bridge|Outro)")
    p_dir.add_argument("--bars", type=int, default=None)
    p_dir.add_argument("--energy", type=float, default=None)
    p_dir.add_argument("--key-offset", type=int, default=None, help="Section key transposition in semitones (-6..+6)")
    p_dir.add_argument("--key-delta", type=int, default=None, help="Relative semitone shift when duplicating a section")
    p_dir.add_argument("--direction", type=int, default=None, help="-1 to move section earlier, +1 later")
    p_dir.add_argument("--form", default=None, choices=["sketch_45s", "standard_3m15s", "epic_5m30s", "game_loop_64b"])
    p_dir.add_argument("--duration", type=float, default=None, help="Target song duration in seconds (30..600)")
    p_dir.add_argument("--lyrics", default=None, help="Pipe-separated lyric lines ('句1|句2')")
    p_dir.add_argument("--chords", default=None, help="Comma-separated chord symbols ('Fmaj7,E7,Am7,Gm7')")
    p_dir.add_argument("--tab", default=None, choices=["structure", "lyrics", "pianoroll", "preview"])
    p_dir.add_argument("--summary", default=None, help="Human-readable banner message shown on right-hand DAW")
    p_dir.add_argument("--no-audition", action="store_true", help="Do not trigger auto-audition even if UI toggle is on")
    p_dir.add_argument("--render", action="store_true", help="Also synthesize WAV + run 4-Gate QA immediately")
    p_dir.add_argument("--sample-rate", type=int, default=DEFAULT_SAMPLE_RATE)
    p_dir.set_defaults(func=_cmd_director)

    p_proj = sub.add_parser("projects", parents=[sub_common], help="List all saved local projects")
    p_proj.set_defaults(func=_cmd_projects)

    for cmd in ("read-character", "cover-recipe"):
        card = sub.add_parser(cmd, parents=[sub_common], help="Use an explicit local character slot")
        card.add_argument("--slot", required=True, help="Existing directory for external character cards")
        card.add_argument("--file", required=True, help="visual_dna.json or *.character-card.json")
        if cmd == "cover-recipe":
            card.add_argument("--index", type=int, default=0, help="Zero-based character index")
            card.add_argument("--out-dir", required=True, help="Existing external recipe directory")
            card.add_argument("--slug", required=True)
        card.set_defaults(func=_cmd_open_protocol)

    flow = sub.add_parser("handoff-flow", parents=[sub_common], help="Export an unapproved Flow draft")
    flow.add_argument("project_id")
    flow.add_argument("--flow-projects", required=True, help="Existing Flow projects directory")
    flow.add_argument("--slug", required=True, help="New, unused project identifier")
    flow.set_defaults(func=_cmd_open_protocol)

    p_bridge = sub.add_parser("project-bridge", parents=[sub_common], help="Serve a project operation for MCP")
    configure_project_bridge_parser(p_bridge)

    from studio_core.anime_audio_cli import configure_anime_audio
    configure_anime_audio(sub, sub_common)
    from studio_core.music_kitchen_cli import configure_music_kitchen
    configure_music_kitchen(sub, sub_common)

    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_stdio_utf8()
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
