"""Explicit local slots. Exchange files only, never invoke the target application."""
from __future__ import annotations

import io
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

import soundfile as sf

from ..audio_qa_gate import compute_blueprint_hash
from ..character import label, read_character_slot
from ..dry_ownership import active_owner_version, open_leaves, read_active_index, require_legacy_index
from ..safe_fs import (
    assert_safe_root_dir, directory_session, replace_session_entry,
    open_session_file, safe_read_bytes, sha256_bytes, write_session_file,
)
from .export_suite import verify_render_credential
from .storyboard_grid import storyboard


_GENERATION = re.compile(r"gen_\d{8}_\d{6}_[0-9a-f]{8}")


def _encoded(record):
    return json.dumps(record, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def _target(directory, slug):
    if (not isinstance(slug, str) or not re.fullmatch(r"[A-Za-z0-9_-]{2,64}", slug)
            or re.fullmatch(r"CON|NUL|PRN|AUX|(?:COM|LPT)[1-9]", slug, re.I)):
        raise ValueError("Invalid handoff slug")
    root = assert_safe_root_dir(directory)
    if root.is_relative_to(Path(__file__).resolve().parents[2]):
        raise ValueError("Choose an external output slot, not the source tree")
    return root


def _write(dest, name, raw):
    write_session_file(dest, name, lambda stream: stream.write(raw))


def cover_recipe(profile):
    """Compile a projected profile, not the original card, to a review-only preset."""
    name = label(profile["name"])
    stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    subject = ", ".join(["album cover", "hand-painted portrait", name,
                         *map(label, profile["tags"]), *map(label, profile["props"]),
                         *profile["colors"]])[:480]
    digest = sha256_bytes(subject.encode())
    ident = "musewish_" + digest[:16]
    title = name + " · 单曲封面"
    tier, gate = "safe_720p", "review_first"
    hat = dict(id="hat_1", kind="hat_workflow_entry", category="preset_hat", arch="illustrious",
               params=dict(tier=tier, gateMode=gate, seed=int(digest[:7], 16) or 1),
               inputs={}, nextId="macro_1")
    macro = dict(id="macro_1", kind="macro_quick_preset", category="preset_hat", arch="universal",
                 params=dict(presetId="delicate_brush_anime_wallpaper", subjectPrompt=subject,
                             tier=tier), inputs={})
    return dict(
        format="comfy-scratch-recipe", schemaVersion=1, review_first=True, macros=[],
        metadata=dict(recipeId=ident, titleZh=title, summaryZh="导入后先预览，再人工确认生成。",
                      exportedAt=stamp, pluginVersion="0.3.2", arch="illustrious", recommendedTier=tier),
        dependencies=dict(requiredModelPacks=[], requiredCustomNodes=[], referencedLoras=[]),
        workspace=dict(schemaVersion=1, workspaceId=ident, title=title, updatedAt=stamp,
                       rootHatId=hat["id"], detachedRootIds=[], gateMode=gate,
                       blocks={hat["id"]: hat, macro["id"]: macro}),
    )


def export_cover(slot, filename, directory, slug, index=0):
    profiles = read_character_slot(slot, filename)
    if not 0 <= index < len(profiles):
        raise ValueError("Character index out of range")
    raw = _encoded(cover_recipe(profiles[index]))
    target = slug + ".csrecipe.json"
    tmp = ".cover_" + uuid.uuid4().hex
    with directory_session(_target(directory, slug)) as parent:
        _write(parent, tmp, raw)
        try:
            replace_session_entry(parent, tmp, target, replace=False)
        except BaseException:
            parent.remove(tmp)
            raise
    return target


def _shots(grid):
    """Break long sections into 0.5–30 s shots without cumulative rounding drift."""
    total = grid["duration_ms"]
    if type(total) is not int or not 500 <= total <= 660000:
        raise ValueError("Unsupported song duration")
    shots, start, cursor = [], 0, 0
    for cut in grid["section_cuts"]:
        end = cut["end_ms"]
        if (type(end) is not int or cut["start_ms"] != cursor or not cursor < end <= total):
            raise ValueError("Section cuts must be continuous and ordered")
        cursor = end
        if end - start < 500 or 0 < total - end < 500:
            continue
        count = (end - start + 29999) // 30000
        length, remainder = divmod(end - start, count)
        for part in range(count):
            shots.append(dict(
                shot_id=f"s{len(shots)+1:02d}", kind="flow_narrative_video",
                duration_sec=(length + (part < remainder)) / 1000,
                native_download_res="720p",
                prompt_5block=dict(
                    framing_and_light="Wide shot, natural light",
                    subject_and_texture="A coastal road, hand-painted sky and textured paper",
                    single_continuous_action=("Track a wave to shore" if cut.get("climax")
                                              else "Slow push toward the horizon"),
                    hard_negatives="No logos or watermarks", audio_foley_suffix="No music")))
        start = end
    if start != total:
        raise ValueError("Incomplete section cuts")
    return shots


def flow_project(grid, slug):
    if grid.get("schema") != "MuseWish/beat-grid/1":
        raise ValueError("Expected MuseWish/beat-grid/1")
    return dict(
        project_id=slug, title=label(grid["title"]) or slug, mode="narrative_cut",
        provider="flow_inbox", aspect_ratio="16:9", fps=60,
        quote_budget=dict(approved_by_user=False, double_confirmed=False),
        ecosystem_links=dict(muse_wish_project_json="beat_grid_storyboard.json",
                             external_bgm_path="bgm_master.wav", vocal_dry_path="vocal_dry.wav"),
        shots=_shots(grid),
    )


def _wave_info(data):
    if not data.startswith(b"RIFF") or data[8:12] != b"WAVE" or len(data) > 512 << 20:
        raise ValueError("Expected a bounded RIFF/WAVE recording")
    info = sf.info(io.BytesIO(data))
    if (info.format not in ("WAV", "WAVEX") or info.channels not in (1, 2)
            or not 8000 <= info.samplerate <= 192000 or not 0 < info.duration <= 665):
        raise ValueError("Unsupported audio format or duration")
    return info


def handoff_flow(directory, slug, grid, bgm_master, vocal_dry):
    """Stage the four files as one non-overwriting, unapproved Flow draft."""
    target = _target(directory, slug)
    project = flow_project(grid, slug)
    master, vocal = _wave_info(bgm_master), _wave_info(vocal_dry)
    if (abs(master.duration - vocal.duration) > 2 or
            abs(master.duration - grid["duration_ms"] / 1000) > 3):
        raise ValueError("The song, master and dry vocal are not time-aligned")
    tmp = ".flow_" + uuid.uuid4().hex
    with directory_session(target) as parent:
        identity = None
        try:
            with parent.new_directory(tmp) as dest:
                identity = dest.identity
                _write(dest, "bgm_master.wav", bgm_master)
                _write(dest, "vocal_dry.wav", vocal_dry)
                _write(dest, "beat_grid_storyboard.json", _encoded(grid))
                _write(dest, "video_project.json", _encoded(project))
            replace_session_entry(parent, tmp, slug, directory=True, replace=False, expected=identity)
            identity = None
        finally:
            if identity is not None:
                parent.remove(tmp, expected=identity, recursive=True)
    return project


def _verified(root, name, digest, limit):
    raw = safe_read_bytes(root, name, max_bytes=limit)
    if sha256_bytes(raw) != digest:
        raise ValueError("Render changed: " + name)
    return raw


def _verified_pinned(directory, name, digest, limit):
    with open_session_file(directory, name, max_bytes=limit) as stream:
        raw = stream.read(limit + 1)
    if not 0 < len(raw) <= limit or sha256_bytes(raw) != digest:
        raise ValueError("Render changed: " + name)
    return raw


def _verify_flow_render(project, root, cred):
    ok, reason = verify_render_credential(
        root, expected_blueprint_hash=compute_blueprint_hash(project.blueprint),
        expected_sample_rate=cred["sample_rate"], expected_engine_mode=project.engine_mode,
        credential=cred, require_game_layers=project.blueprint.game_loop_mode)
    if not ok:
        raise ValueError("Stale or incomplete render: " + reason)


def _owned_flow_inputs(store, project, root, cred):
    # Snapshot and actual borrowed artifacts must still belong to the same
    # pinned local project. Release the read lock before output installation.
    with store.project_session(project.project_id, stable=True) as project_dir:
        latest = store.load_project(project.project_id)
        if (latest.revision != project.revision or latest.instance_id != project.instance_id
            or latest.render_manifests.get("audio") != cred
            or latest._directory_identity != project_dir.identity
            or project._directory_identity != project_dir.identity):
            raise ValueError("Render project changed before Flow handoff")
        _verify_flow_render(project, root, cred)
        with project_dir.directory(("audio",)) as audio:
            idx = read_active_index(audio, cred, expected_tracks=cred["stems"])
            vocal = idx.tracks.get("vocal")
            if vocal is None:
                raise ValueError("A verified dry vocal is required")
            grid = storyboard(project.blueprint, credential=cred, owned_audio=(audio, idx))
            with audio.directory((cred["generation_id"],)) as wet:
                master = _verified_pinned(wet, "master.wav", cred["master"]["sha256"], 256 << 20)
            with open_leaves(audio, idx, (vocal,)) as read:
                voice = read(vocal)
    return grid, master, voice


def export_flow(store, project_id, directory, slug):
    """Resolve pinned render generations, including reused dry audio after a hot remix."""
    project = store.load_project(project_id)
    bp = project.blueprint
    cred = project.render_manifests.get("audio") or {}
    gen = cred.get("generation_id", "")
    owner = cred.get("dry_generation") or gen
    if (not all(isinstance(n, str) and _GENERATION.fullmatch(n) for n in (gen, owner))
            or cred.get("generation_dir") != "audio/" + gen or not cred.get("dry_digest")
            or cred.get("active_variant") != (project.active_variant or "A")):
        raise ValueError("Render this arrangement with dry tracks first")
    audio = store.projects_dir / store.validate_project_id(project.project_id) / "audio"
    root, dry = audio / gen, audio / owner
    if active_owner_version(cred) is not None:
        grid, master, vocal = _owned_flow_inputs(store, project, root, cred)
        return handoff_flow(directory, slug, grid, master, vocal)
    _verify_flow_render(project, root, cred)
    index = json.loads(_verified(dry, "dry/index.json", cred["dry_digest"], 1 << 20))
    require_legacy_index(index)
    vocal_hash = index["files"].get("vocal")
    if not vocal_hash:
        raise ValueError("A verified dry vocal is required")
    grid = storyboard(bp, dry, cred)
    master = _verified(root, "master.wav", cred["master"]["sha256"], 256 << 20)
    vocal = _verified(dry, "dry/vocal.wav", vocal_hash, 512 << 20)
    return handoff_flow(directory, slug, grid, master, vocal)
