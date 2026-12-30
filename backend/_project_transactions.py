"""The filesystem and transaction protocol owned by the commit worker."""

from __future__ import annotations

import hashlib
import json
import re
import time
from contextlib import contextmanager
from pathlib import Path

from backend._dry_owner_transactions import authorize_dry_stage, retained_dry_roots
from backend.project_store import (
    ProjectExistsError, RevisionConflictError, evaluate_release_qualification,
    validate_section_locks_invariance,
)
from studio_core.models import SongProject, WishBlueprint, compute_blueprint_hash, utc_now_iso, validate_blueprint_strict
from studio_core.safe_fs import (
    directory_session, open_session_file, replace_session_entry, session_lock, write_session_file,
)


def read_json(directory, name: str):
    with open_session_file(directory, name) as stream:
        return json.load(stream)


def write_json(directory, name: str, value) -> None:
    data = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    write_session_file(directory, name, lambda stream: stream.write(data))


@contextmanager
def bound_control(path: Path, roots: tuple, *, initialize: bool):
    with directory_session(path, create=initialize) as control:
        if initialize:
            with session_lock(control, "root.lock"):
                try:
                    bound = read_json(control, "root.json")
                except FileNotFoundError:
                    write_json(control, "root.json", {"identities": roots})
                    bound = {"identities": roots}
        else:
            bound = read_json(control, "root.json")
        if tuple(map(tuple, bound["identities"])) != tuple(map(tuple, roots)):
            raise ValueError("Configured project root identity changed")
        yield control


def read_project(directory) -> SongProject:
    project = SongProject.from_dict(read_json(directory, "project.json"), strict=False)
    if not project.instance_id:
        project.instance_id = "legacy-" + hashlib.sha256(repr(directory.identity).encode()).hexdigest()
    project._directory_identity = directory.identity
    return project


def _project_result(project: SongProject, directory_identity) -> dict:
    return {**project.to_dict(), "_directory_identity": directory_identity}


def _conflict(request: dict, current: int, reason: str):
    return RevisionConflictError(request["pid"], request.get("revision", 0), current, reason=reason)


def _same_receipt(receipt: dict, request: dict) -> bool:
    if receipt.get("id") != request["tx"]:
        return False
    if receipt.get("digest") != request["digest"]:
        raise ValueError("Transaction ID reused with a different request")
    return True


def history_stack(project: SongProject, direction: str) -> list[dict]:
    return list(project.last_commit_tx.get("history", {}).get(direction, []))


def _snapshot(project: SongProject) -> dict:
    return {"blueprint": project.blueprint.to_dict(), "active_variant": project.active_variant,
            "engine_mode": project.engine_mode}


def _snapshot_bytes(snapshot: dict) -> bytes:
    return json.dumps(snapshot, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


def read_checkpoint(directory, project: SongProject, direction: str) -> dict:
    stack = history_stack(project, direction)
    if not stack:
        raise FileNotFoundError(f"No {direction} checkpoint available for this project.")
    key = stack[-1]["key"]
    if not re.fullmatch(r"[0-9a-f]{64}", key):
        raise ValueError("Invalid checkpoint identifier")
    with open_session_file(directory, f".history/{key}.json") as fh:
        data = fh.read()
    if hashlib.sha256(data).hexdigest() != key:
        raise ValueError("Checkpoint digest mismatch")
    return {**json.loads(data), "summary": stack[-1]["summary"]}


def _stage_history(directory, disk: SongProject, request: dict, before: dict) -> dict:
    """Publish only a stack pointer with project.json after flushing the new snapshot."""
    stacks = {k: history_stack(disk, k) for k in ("undo", "redo")}
    direction = request.get("history_action", "edit")
    if direction in stacks:
        if not stacks[direction]:
            raise _conflict(request, disk.revision, "Checkpoint unavailable")
        summary = stacks[direction].pop()["summary"]
        target = "redo" if direction == "undo" else "undo"
    else:
        summary = request.get("summary") or "编辑工程"
        target = "undo"
        stacks["redo"].clear()
    data = _snapshot_bytes(before)
    key = hashlib.sha256(data).hexdigest()
    write_session_file(directory, f".history/{key}.json", lambda fh: fh.write(data))
    stacks[target] = [*stacks[target][-9:], {"key": key, "summary": summary}]
    return stacks


def _recover_unreferenced(directory, project: SongProject) -> None:
    retained = {entry["key"] + ".json" for direction in ("undo", "redo")
                for entry in history_stack(project, direction)}
    try:
        with directory.directory((".history",)) as history:
            for name in history.names():
                if name not in retained and re.fullmatch(r"[0-9a-f]{64}\.json", name):
                    history.remove(name)
    except (OSError, ValueError):
        pass
    keep = set()
    for artifact in project.artifacts.values():
        parts = Path(str(artifact)).parts
        if len(parts) > 1:
            keep.add((parts[0].casefold(), parts[1].casefold()))
    for manifest in project.render_manifests.values():
        if isinstance(manifest, dict):
            dry = manifest.get("dry_generation")
            if isinstance(dry, str) and re.fullmatch(r"gen_\d{8}_\d{6}_[0-9a-f]{8}", dry):
                keep.add(("audio", dry))
            parts = Path(str(manifest.get("generation_dir") or "")).parts
            if len(parts) > 1:
                keep.add((parts[0].casefold(), parts[1].casefold()))
    audio_collectible = True
    try:
        for owner in retained_dry_roots(directory, project.render_manifests.get("audio", {})):
            keep.add(("audio", owner))
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        # The current audio index didn't prove its complete ownership closure.
        # Leave audio alone; unrelated history and export cleanup still apply.
        audio_collectible = False
    for area in ("audio", "export"):
        if area == "audio" and not audio_collectible:
            continue
        try:
            with directory.directory((area,)) as parent:
                for entry in parent.names():
                    if entry.startswith("gen_") and (area, entry.casefold()) not in keep:
                        try:
                            parent.remove(entry, recursive=True)
                        except (OSError, ValueError):
                            pass
        except (OSError, ValueError):
            continue


def _apply_save(request: dict, disk: SongProject, directory) -> SongProject:
    incoming = SongProject.from_dict(request["project"], strict=True)
    validate_blueprint_strict(incoming.blueprint)
    if incoming.active_variant == disk.active_variant:
        persisted = disk.blueprint.sections
    elif incoming.active_variant in disk.variants:
        persisted = WishBlueprint.from_dict(disk.variants[incoming.active_variant], strict=False).sections
    else:
        persisted = []
    validate_section_locks_invariance(persisted, incoming.blueprint.sections, project_id=disk.project_id,
                                      allow_unlock_ids=set(request["unlock"]))
    incoming.variants[incoming.active_variant] = incoming.blueprint.to_dict()
    if not evaluate_release_qualification(incoming, directory=directory)["qualified"]:
        incoming.artifacts.pop("bundle_zip", None)
    return incoming


def _apply_lock(request: dict, disk: SongProject) -> None:
    section = next((sec for sec in disk.blueprint.sections if sec.id == request["section_id"]), None)
    if section is None:
        raise FileNotFoundError(f"Section '{request['section_id']}' not found")
    locked = request["locked"] if isinstance(request["locked"], bool) else not section.locked
    if section.locked != locked:
        disk.artifacts.pop("bundle_zip", None)
    section.locked = locked
    disk.variants[disk.active_variant] = disk.blueprint.to_dict()


def _apply_artifacts(request: dict, disk: SongProject, directory) -> None:
    updates = request["updates"]
    disk.artifacts.update(updates["artifacts"])
    for key in updates.get("remove", ()):
        disk.artifacts.pop(key, None)
    manifest = updates["manifest"]
    disk.render_manifests[updates["scope"]] = {**manifest, "committed_revision": disk.revision + 1}
    if updates.get("engine_mode") is not None:
        disk.engine_mode = updates["engine_mode"]
    if updates.get("qa") is not None:
        disk.qa_report = updates["qa"]
    if updates["scope"] == "export":
        default = disk.artifacts.get("master_wav") or ""
        independent = isinstance(default, str) and Path(default).parts[:1] == ("audio",)
        if independent:
            try:
                with open_session_file(directory, default):
                    return
            except (OSError, ValueError):
                pass
        disk.artifacts["master_wav"] = disk.artifacts["export_master_wav"]


def _expire(leases: dict, now_wall: float, now_clock: float) -> dict:
    return {key: value for key, value in leases.items()
            if now_wall < value["expires"] and value["started"] <= now_clock < value["started"] + 30}


def _prepare(request: dict, disk: SongProject, control, state_file: str, state: dict) -> dict:
    now = time.time()
    clock = time.monotonic()
    leases = _expire(state.get("leases", {}), now, clock)
    issued = state.setdefault("issued_preparations", {})
    token = request["tx"]
    if token in issued:
        if issued[token] != request["digest"]:
            raise ValueError("Preparation transaction ID reused with a different request")
        if token not in leases:
            raise _conflict(request, disk.revision, "Project preparation lease expired or was already consumed")
        return {"token": token, "epoch": leases[token]["epoch"]}
    state["epoch"] = int(state.get("epoch", 0)) + 1
    lease = {"epoch": state["epoch"], "started": clock, "expires": now + 30,
             "instance": disk.instance_id, "revision": disk.revision}
    issued[token] = request["digest"]
    leases[token] = lease
    state["leases"] = leases
    write_json(control, state_file, state)
    return {"token": token, "epoch": lease["epoch"]}


def _consume(request: dict, disk: SongProject, control, name: str, state: dict) -> None:
    lease = request.get("lease")
    if lease is None:
        return
    # A new preparation fences expired tokens under this same project lock.
    # Until that takeover, elapsed render/queue time alone cannot invalidate QA.
    leases = state.get("leases", {})
    active = leases.get(lease["token"])
    if (active is None or active["epoch"] != lease["epoch"] or active["instance"] != disk.instance_id
            or active["revision"] != request["revision"]):
        state["leases"] = leases
        write_json(control, name, state)
        raise _conflict(request, disk.revision, "Project preparation lease expired or was already consumed")
    del leases[lease["token"]]
    state["leases"] = leases


def _mutate(request: dict, root, control, state_name: str, state: dict, receipt: dict) -> dict | None:
    pid = request["pid"]
    operation = request["op"]
    try:
        with root.directory((pid,)) as directory:
            disk = read_project(directory)
            if _same_receipt(disk.last_commit_tx, request):
                _recover_unreferenced(directory, disk)
                return _project_result(disk, directory.identity)
    except FileNotFoundError:
        disk = None

    pending_delete = state.get("delete_pending")
    if pending_delete:
        if disk is None or disk._directory_identity != tuple(pending_delete["directory"]):
            with root.directory((pending_delete["trash"],)) as trash:
                if trash.identity != tuple(pending_delete["directory"]):
                    raise ValueError("Pending delete directory identity changed")
            _finish_delete(root, control, state_name, state, pending_delete)
        else:
            state.pop("delete_pending")
            write_json(control, state_name, state)
    if _same_receipt(state.get("delete_receipt", {}), request):
        _clean_delete(root, state.get("delete_trash", {}))
        return {"deleted": True}

    if operation == "create":
        creates = state.setdefault("create_attempts", {})
        if request["tx"] in creates:
            if creates[request["tx"]] != request["digest"]:
                raise ValueError("Create transaction ID reused with a different request")
            raise _conflict(request, disk.revision if disk else 0, "Create transaction can no longer publish")
        if disk is not None:
            raise ProjectExistsError(f"Project '{pid}' already exists")
        if pid.casefold() in {name.casefold() for name in root.names()}:
            raise ProjectExistsError(f"Project '{pid}' already has a directory")
        project = SongProject.from_dict(request["project"], strict=True)
        project.last_commit_tx = {**receipt, "committed_revision": 1}
        creates[request["tx"]] = request["digest"]
        write_json(control, state_name, state)
        pending = ".create_" + request["tx"]
        with root.new_directory(pending) as stage:
            stage_id = stage.identity
            write_json(stage, "project.json", project.to_dict())
        replace_session_entry(root, pending, pid, directory=True, replace=False, expected=stage_id)
        return _project_result(project, stage_id)

    if disk is None:
        raise FileNotFoundError(f"Project '{pid}' not found")

    expected_directory = request.get("project_identity")
    if (disk.revision != request["revision"] or disk.instance_id != request["instance"]
            or (expected_directory is not None and tuple(expected_directory) != disk._directory_identity)):
        if operation == "revoke":
            return None
        raise _conflict(request, disk.revision, "Project revision or instance changed before commit")
    if operation == "prepare":
        return _prepare(request, disk, control, state_name, state)

    with root.directory((pid,)) as directory:
        if directory.identity != disk._directory_identity:
            raise _conflict(request, disk.revision, "Project directory identity changed")
        project_identity = directory.identity
        if operation in ("artifact", "revoke"):
            if (compute_blueprint_hash(disk.blueprint) != request["hash"]
                    or disk.active_variant != request["variant"]):
                if operation == "revoke":
                    return None
                raise _conflict(request, disk.revision, "Blueprint or active variant changed before commit")
            if operation == "artifact" and request.get("engine") not in (None, disk.engine_mode):
                raise _conflict(request, disk.revision, "Engine mode changed before commit")
        _consume(request, disk, control, state_name, state)
        attempts = state.get("attempts", {})
        if (attempts.get("instance"), attempts.get("revision")) != (disk.instance_id, disk.revision):
            attempts = {"instance": disk.instance_id, "revision": disk.revision, "ids": []}
        if request["tx"] in attempts["ids"]:
            raise _conflict(request, disk.revision, "Interrupted commit did not publish this transaction")
        attempts["ids"].append(request["tx"])
        state["attempts"] = attempts

        if operation == "delete":
            pending = {
                "instance": disk.instance_id, "receipt": receipt, "directory": project_identity,
                "trash": ".deleted_" + request["tx"],
            }
            state["delete_pending"] = pending
            write_json(control, state_name, state)
        else:
            write_json(control, state_name, state)

            receipt["history"] = disk.last_commit_tx.get("history", {})
            before = _snapshot(disk) if operation in ("save", "lock") else None
            if operation == "save":
                result = _apply_save(request, disk, directory)
            else:
                result = disk
                if operation == "lock":
                    _apply_lock(request, result)
                elif operation == "revoke":
                    manifest = dict(result.render_manifests.get("export") or {})
                    if (manifest.get("generation_id") != request["generation"]
                            or result.artifacts.get("bundle_zip") != request["bundle"]):
                        return None
                    result.artifacts.pop("bundle_zip", None)
                    manifest.update(release_qualified=False, qa_passed=False,
                                    release_revoked_reason=request["reason"], revoked_at=utc_now_iso())
                    result.render_manifests["export"] = manifest
                elif operation == "artifact":
                    stage = request["stage"]
                    authorize_dry_stage(directory, disk, request["updates"], stage)
                    _apply_artifacts(request, result, directory)
                    with directory.directory((stage["area"],)) as area:
                        if area.identity != tuple(stage["parent"]):
                            raise ValueError("Staging parent identity changed")
                        replace_session_entry(area, stage["source"], stage["target"], directory=True,
                                              replace=False, expected=stage["identity"])
                else:
                    raise ValueError("Unsupported project transaction")
            if before is not None and (request.get("history_action") or before != _snapshot(result)):
                receipt["history"] = _stage_history(directory, disk, request, before)
            result.instance_id = request["instance"]
            result.revision = request["revision"] + 1
            result.updated_at = utc_now_iso()
            result.last_commit_tx = {**receipt, "committed_revision": result.revision}
            # Return the very snapshot we persist. The identity is transport
            # metadata and must never be embedded in project.json.
            published = result.to_dict(copy_notes=False)
            try:
                write_json(directory, "project.json", published)
            except OSError:
                if operation == "artifact" and not _same_receipt(read_project(directory).last_commit_tx, request):
                    with directory.directory((stage["area"],)) as area:
                        if area.identity == tuple(stage["parent"]):
                            area.remove(stage["target"], expected=stage["identity"], recursive=True)
                raise
            _recover_unreferenced(directory, result)
    if operation == "delete":
        replace_session_entry(root, pid, pending["trash"], directory=True, replace=False,
                              expected=project_identity)
        return _finish_delete(root, control, state_name, state, pending)
    return {**published, "_directory_identity": project_identity}


def _finish_delete(root, control, state_name: str, state: dict, pending: dict) -> dict:
    state["delete_receipt"] = pending["receipt"]
    state["delete_trash"] = pending
    state.pop("delete_pending", None)
    state["leases"] = {}
    write_json(control, state_name, state)
    _clean_delete(root, pending)
    return {"deleted": True}


def _clean_delete(root, pending: dict) -> None:
    if pending:
        try:
            root.remove(pending["trash"], expected=pending["directory"], recursive=True)
        except (OSError, ValueError):
            pass


def execute(request: dict):
    roots = tuple(map(tuple, request["roots"]))
    with directory_session(request["root"], expected=roots[-1]) as root:
        if root.ancestry != roots:
            raise ValueError("Configured project root or ancestor identity changed")
        with bound_control(Path(request["control"]), roots, initialize=True) as control:
            key = request["pid"].casefold()
            with session_lock(control, key + ".lock"):
                filename = key + ".json"
                try:
                    state = read_json(control, filename)
                except FileNotFoundError:
                    state = {}
                receipt = {"id": request["tx"], "digest": request["digest"], "op": request["op"]}
                return _mutate(request, root, control, filename, state, receipt)
