"""Persistent Local Project & Style Persona Store for MuseWish Studio (100% MIT Clean-Room)."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import uuid
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from studio_core.models import (
    SectionSpec,
    SongProject,
    StyleDNA,
    WishBlueprint,
    compute_blueprint_hash,
    utc_now_iso,
    validate_blueprint_strict,
)
from studio_core.safe_fs import (
    assert_safe_descendant,
    directory_session,
    is_reparse_or_symlink,
    open_session_file,
    resolve_data_root,
    session_lock,
    write_session_file,
)

DEFAULT_WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PROJECTS_DIR = resolve_data_root(DEFAULT_WORKSPACE_ROOT) / "projects"

_PROJECT_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}$")
_RESERVED_NAMES = {"_personas", "_uploads", "_tmp", "con", "prn", "aux", "nul"}


class ProjectExistsError(FileExistsError):
    """Raised when attempting to create a project with an ID that already exists."""


class RevisionConflictError(RuntimeError):
    """Raised when saving against a stale project revision or lost lock ownership."""

    def __init__(self, project_id: str, expected_revision: int, current_revision: int, reason: str = "") -> None:
        self.project_id = project_id
        self.expected_revision = int(expected_revision)
        self.current_revision = int(current_revision)
        detail = (
            reason
            or f"Revision conflict for project '{project_id}': expected revision {self.expected_revision}, "
            f"current revision on disk is {self.current_revision}."
        )
        super().__init__(detail)


class LockedSectionError(RevisionConflictError):
    """Raised when a mutation attempts to modify, delete, or implicitly unlock a locked section."""


def section_content_snapshot(sec: SectionSpec) -> dict[str, Any]:
    """Returns canonical section content excluding the `locked` flag for lock-invariance checks."""
    d = sec.to_dict()
    d.pop("locked", None)
    return d


def validate_section_locks_invariance(
    persisted_sections: list[SectionSpec],
    candidate_sections: list[SectionSpec],
    *,
    project_id: str = "",
    allow_unlock_ids: set[str] | None = None,
) -> None:
    """Validates final candidate sections against the authoritative persisted locked-section snapshot.

    Enforces:
    - No duplicate section IDs in `candidate_sections`.
    - No deletion of any persisted locked section.
    - No content mutation of any persisted locked section.
    - No implicit unlock (`locked=False`) unless explicitly listed in `allow_unlock_ids`.
    """
    persisted_locked_ids = {s.id for s in persisted_sections if s.locked}
    candidate_by_id: dict[str, SectionSpec] = {}
    for sec in candidate_sections:
        if sec.id in candidate_by_id:
            if sec.id in persisted_locked_ids:
                raise LockedSectionError(
                    project_id,
                    expected_revision=0,
                    current_revision=0,
                    reason=f"Duplicate section id '{sec.id}' blocked on locked section.",
                )
            raise ValueError(f"Duplicate section id '{sec.id}' is not allowed.")
        candidate_by_id[sec.id] = sec

    allowed_unlocks = set(allow_unlock_ids or set())
    for old_sec in persisted_sections:
        if not old_sec.locked:
            continue
        new_sec = candidate_by_id.get(old_sec.id)
        if new_sec is None:
            raise LockedSectionError(
                project_id,
                expected_revision=0,
                current_revision=0,
                reason=f"Cannot delete locked section '{old_sec.id}'; unlock it explicitly first.",
            )
        if section_content_snapshot(old_sec) != section_content_snapshot(new_sec):
            raise LockedSectionError(
                project_id,
                expected_revision=0,
                current_revision=0,
                reason=f"Cannot modify locked section '{old_sec.id}'; unlock it explicitly before editing.",
            )
        if not new_sec.locked and old_sec.id not in allowed_unlocks:
            raise LockedSectionError(
                project_id,
                expected_revision=0,
                current_revision=0,
                reason=(
                    f"Cannot implicitly unlock section '{old_sec.id}' inside a blueprint/sections payload; "
                    "submit an explicit section_locks unlock request separately."
                ),
            )


def evaluate_release_qualification(
    project: SongProject,
    project_dir: Path | None = None,
    *,
    directory=None,
) -> dict[str, Any]:
    """Computes live release qualification strictly bound to current blueprint, variant, QA, and originality."""
    current_hash = compute_blueprint_hash(project.blueprint)
    active_variant = project.active_variant or "A"
    orig_guard = project.blueprint.provenance.get("originality_guard") or {}
    orig_status = str(orig_guard.get("status") or "not_applicable")
    bundle_rel = str(project.artifacts.get("bundle_zip") or "").strip()
    exp_cred = project.render_manifests.get("export")

    def _file_ok(rel: str) -> bool:
        if not rel:
            return False
        if directory is not None:
            try:
                with open_session_file(directory, rel):
                    return True
            except (OSError, ValueError):
                return False
        if project_dir is None:
            return True
        try:
            p = assert_safe_descendant(project_dir, project_dir / Path(rel), allow_equal=False)
            return p.is_file() and not is_reparse_or_symlink(p)
        except Exception:
            return False

    if orig_status in ("collision", "review_required"):
        return {
            "qualified": False,
            "reason": f"originality_{orig_status}",
            "bundle_zip": "",
            "generation_id": str((exp_cred or {}).get("generation_id", "")) if isinstance(exp_cred, dict) else "",
            "blueprint_hash": current_hash,
            "committed_blueprint_hash": str((exp_cred or {}).get("blueprint_hash", "")) if isinstance(exp_cred, dict) else "",
            "active_variant": active_variant,
            "originality_status": orig_status,
        }

    if isinstance(exp_cred, dict) and exp_cred:
        committed_hash = str(exp_cred.get("blueprint_hash") or "")
        committed_variant = str(exp_cred.get("active_variant") or active_variant)
        committed_zip_rel = str(exp_cred.get("bundle_zip_rel") or "")
        qa_passed = bool(exp_cred.get("qa_passed", project.qa_report.get("passed", False)))
        cred_qualified = bool(exp_cred.get("release_qualified", False))
        cred_orig = str(exp_cred.get("originality_status") or orig_status)

        if not cred_qualified:
            reason = str(exp_cred.get("release_revoked_reason") or "release_not_qualified")
            qualified = False
        elif not qa_passed:
            reason = "qa_failed"
            qualified = False
        elif cred_orig in ("collision", "review_required"):
            reason = f"originality_{cred_orig}"
            qualified = False
        elif committed_hash != current_hash:
            reason = "stale_after_blueprint_edit"
            qualified = False
        elif committed_variant != active_variant:
            reason = "stale_after_variant_switch"
            qualified = False
        elif not bundle_rel or (committed_zip_rel and bundle_rel != committed_zip_rel):
            reason = "bundle_reference_missing_or_mismatched"
            qualified = False
        elif not _file_ok(bundle_rel):
            reason = "bundle_file_missing_or_unsafe"
            qualified = False
        else:
            reason = "qualified"
            qualified = True

        return {
            "qualified": qualified,
            "reason": reason,
            "bundle_zip": bundle_rel if qualified else "",
            "generation_id": str(exp_cred.get("generation_id") or ""),
            "blueprint_hash": current_hash,
            "committed_blueprint_hash": committed_hash,
            "active_variant": active_variant,
            "originality_status": orig_status,
        }

    # Backward-compatible evaluation for legacy projects lacking `render_manifests["export"]`
    qa = project.qa_report or {}
    qa_passed = bool(qa.get("passed"))
    qa_hash = str(qa.get("blueprint_hash") or "")
    if not bundle_rel:
        reason = "no_export_bundle"
        qualified = False
    elif not qa_passed:
        reason = "qa_failed"
        qualified = False
    elif qa_hash != current_hash:
        reason = "stale_after_blueprint_edit"
        qualified = False
    elif not _file_ok(bundle_rel):
        reason = "bundle_file_missing_or_unsafe"
        qualified = False
    else:
        reason = "qualified_legacy"
        qualified = True

    return {
        "qualified": qualified,
        "reason": reason,
        "bundle_zip": bundle_rel if qualified else "",
        "generation_id": "",
        "blueprint_hash": current_hash,
        "committed_blueprint_hash": qa_hash,
        "active_variant": active_variant,
        "originality_status": orig_status,
    }


def _slug_ascii(text: str, max_len: int = 20) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", text or "").strip("_").lower()
    return cleaned[:max_len]


class _PreparedStage:
    def __init__(self, parent, area: str, lease: dict, paths: tuple[Path, Path, str]) -> None:
        self.parent = parent
        self.area = area
        self.lease = lease
        self.path, self.final, self.generation = paths
        self._pin = ExitStack()
        self._marker = ExitStack()
        try:
            directory = self._pin.enter_context(parent.new_directory(self.path.name))
            self.identity = directory.identity
            self._marker.enter_context(session_lock(directory, ".stage.active"))
            self._directory = directory
        except BaseException:
            self._pin.close()
            raise

    def handoff(self) -> dict:
        if self._directory is not None:
            directory = self._directory
            self._directory = None
            self._marker.close()
            directory.remove(".stage.active")
        self._pin.close()
        return {"area": self.area, "source": self.path.name, "target": self.final.name,
                "parent": self.parent.identity, "identity": self.identity}

    def close(self) -> None:
        self._marker.close()
        self._pin.close()
        try:
            self.parent.remove(self.path.name, expected=self.identity, recursive=True)
        except (OSError, ValueError):
            pass


def render_commit_updates(render: dict, credential: dict, generation: str, engine: str,
                          qa: dict | None) -> dict:
    artifacts = {"master_wav": f"{generation}/master.wav"}
    artifacts.update({f"stem_{key}": f"{generation}/stems/{key}.wav" for key in render.get("stem_wavs", {})})
    artifacts.update({f"game_layer_{key}": f"{generation}/game_layers/{key}.wav"
                      for key in render.get("game_layer_wavs", {})})
    if render.get("whitebox_reference_wav"):
        artifacts["master_whitebox_wav"] = f"{generation}/master_whitebox.wav"
    return {"scope": "audio", "manifest": credential, "artifacts": artifacts,
            "remove": [] if "master_whitebox_wav" in artifacts else ["master_whitebox_wav"],
            "qa": qa, "engine_mode": engine}


def export_commit_updates(credential: dict, generation: str, bundle: str, qa: dict) -> dict:
    filenames = {"export_master_wav": "master.wav", "midi": "song.mid", "lead_sheet_html": "lead_sheet.html",
                 "lead_sheet_svg": "lead_sheet.svg",
                 "lyric_card_html": "lyric_card.html", "blueprint_json": "blueprint.json",
                 "prompt_tags_txt": "prompt_tags.txt", "qa_report_json": "qa_report.json",
                 "export_render_manifest_json": "render_manifest.json",
                 "musicxml": "score.musicxml", "lrc": "lyrics.lrc",
                 "storyboard": "beat_grid_storyboard.json",
                 "provenance_json": "COMMERCIAL_PROVENANCE.json"}
    if bundle:
        filenames["bundle_zip"] = bundle
    artifacts = {key: f"{generation}/{name}" for key, name in filenames.items()}
    return {"scope": "export", "manifest": credential, "artifacts": artifacts,
            "remove": [] if bundle else ["bundle_zip"], "qa": qa}


class ProjectStore:
    """Atomic, revision-checked, lock-safe, TOCTOU-protected filesystem store for `SongProject` & `StyleDNA`."""

    def __init__(self, projects_dir: str | Path | None = None, *, bind_root: bool = False) -> None:
        default_projects = Path(os.environ.get("MUSEWISH_PROJECTS_DIR") or (resolve_data_root(DEFAULT_WORKSPACE_ROOT) / "projects"))
        self.projects_dir = Path(os.path.abspath(projects_dir or default_projects))
        control = Path(os.environ.get("MUSEWISH_CONTROL_DIR") or (resolve_data_root(DEFAULT_WORKSPACE_ROOT) / ".musewish-control"))
        fingerprint = hashlib.sha256(os.path.normcase(str(self.projects_dir)).encode("utf-8")).hexdigest()
        self.control_dir = Path(os.path.abspath(control)) / fingerprint
        if self.control_dir.is_relative_to(self.projects_dir):
            raise ValueError("Project control directory must be outside the projects root")
        self.personas_dir = self.projects_dir / "_personas"
        try:
            with directory_session(self.projects_dir) as root:
                self._roots = root.ancestry
        except FileNotFoundError:
            if self.control_dir.exists():
                raise ValueError("Configured project root is missing after it was bound")
            with directory_session(self.projects_dir, create=True) as root:
                self._roots = root.ancestry
        expected = os.environ.get("MUSEWISH_EXPECT_ROOT")
        expected_dir = os.environ.get("MUSEWISH_EXPECT_PROJECTS_DIR", str(self.projects_dir))
        if (expected is not None and os.path.normcase(expected_dir) == os.path.normcase(str(self.projects_dir))
                and self._roots != tuple((int(volume), file_id) for volume, file_id in json.loads(expected))):
            raise ValueError("Project root identity differs from the calling session")
        self._check_binding(initialize=bind_root)

    def _check_binding(self, *, initialize: bool = False) -> None:
        from backend._project_transactions import bound_control

        try:
            with bound_control(self.control_dir, self._roots, initialize=initialize):
                pass
        except FileNotFoundError:
            if initialize:
                raise

    @contextlib.contextmanager
    def root_session(self):
        with directory_session(self.projects_dir, expected=self._roots[-1]) as root:
            if root.ancestry != self._roots:
                raise ValueError("Configured project root or ancestor identity changed")
            yield root

    @contextlib.contextmanager
    def project_session(self, project_id: str, *, stable: bool = False):
        pid = self.validate_project_id(project_id)
        with ExitStack() as stack:
            root = stack.enter_context(self.root_session())
            if stable:
                try:
                    control = stack.enter_context(directory_session(self.control_dir))
                    stack.enter_context(session_lock(control, pid.casefold() + ".lock", shared=True, create=False))
                except FileNotFoundError:
                    pass
            yield stack.enter_context(root.directory((pid,)))


    @contextlib.contextmanager
    def stable_audio_snapshot(self, project: SongProject):
        """Pin the current snapshot using its existing cross-process read lock."""
        from backend._project_transactions import read_project

        pid = self.validate_project_id(project.project_id)
        with (
            self.root_session() as root,
            directory_session(self.control_dir) as control,
            session_lock(control, pid.casefold() + ".lock", shared=True, create=False),
            root.directory((pid,)) as directory,
        ):
            current = read_project(directory)
            if (current.revision != project.revision or current.instance_id != project.instance_id
                or current._directory_identity != directory.identity
                or getattr(project, "_directory_identity", None) != directory.identity):
                raise RevisionConflictError(pid, project.revision, current.revision,
                                            reason="Project audio snapshot changed")
            with directory.directory(("audio",)) as audio:
                yield current, audio

    def _request(self, op: str, pid: str, *, revision: int = 0, instance: str = "",
                 tx: str | None = None, **data) -> dict:
        request = {"op": op, "pid": self.validate_project_id(pid), "revision": int(revision),
                   "instance": instance, "tx": tx or uuid.uuid4().hex, "root": str(self.projects_dir),
                   "control": str(self.control_dir), "roots": self._roots, **data}
        request["digest"] = hashlib.sha256(json.dumps(
            request, ensure_ascii=False, sort_keys=True, allow_nan=False,
        ).encode("utf-8")).hexdigest()
        return request

    def _project_request(self, op: str, project: SongProject, /, *, revision: int | None = None, **data) -> dict:
        return self._request(
            op, project.project_id, revision=project.revision if revision is None else revision,
            instance=project.instance_id, project_identity=getattr(project, "_directory_identity", None), **data,
        )

    @staticmethod
    def _project_result(result: dict) -> SongProject:
        project = SongProject.from_dict(result)
        project._directory_identity = tuple(result["_directory_identity"])
        return project

    def _submit(self, request: dict):
        from backend._commit_supervisor import run_commit

        result = run_commit(request)
        if "error" not in result:
            return result["result"]
        message = result["message"]
        error = result["error"]
        if error in ("locked", "conflict"):
            conflict_type = LockedSectionError if error == "locked" else RevisionConflictError
            raise conflict_type(request["pid"], request["revision"], result["current_revision"], reason=message)
        if error == "busy":
            raise TimeoutError(message)
        if error == "missing":
            raise FileNotFoundError(message)
        if error == "exists":
            raise ProjectExistsError(message)
        if error == "invalid":
            raise ValueError(message)
        raise OSError(message)

    @staticmethod
    def validate_project_id(project_id: str) -> str:
        pid = (project_id or "").strip()
        if not pid or pid.lower() in _RESERVED_NAMES or not _PROJECT_ID_RE.match(pid):
            raise ValueError(
                f"Invalid project_id '{project_id}'. Must match ^[a-zA-Z0-9][a-zA-Z0-9_-]{{0,79}}$."
            )
        return pid

    def generate_project_id(self, title: str = "") -> str:
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        short_hex = uuid.uuid4().hex[:6]
        slug = _slug_ascii(title, max_len=16)
        prefix = f"mw_{slug}_" if slug else "mw_"
        return f"{prefix}{ts}_{short_hex}"

    def _verified_projects_root(self) -> Path:
        with self.root_session():
            return self.projects_dir

    def project_dir(self, project_id: str) -> Path:
        pid = self.validate_project_id(project_id)
        root = self._verified_projects_root()
        return assert_safe_descendant(root, root / pid, allow_equal=False)

    def project_json_path(self, project_id: str) -> Path:
        pdir = self.project_dir(project_id)
        return assert_safe_descendant(pdir, pdir / "project.json", allow_equal=False)

    def _safe_subdir(self, project_id: str, subdir_name: str, *, create: bool = True) -> Path:
        with self.project_session(project_id) as base, base.directory((subdir_name,), create=create):
            return self.projects_dir / self.validate_project_id(project_id) / subdir_name

    def audio_dir(self, project_id: str) -> Path:
        return self._safe_subdir(project_id, "audio")

    def export_dir(self, project_id: str) -> Path:
        return self._safe_subdir(project_id, "export")

    def uploads_dir(self, project_id: str) -> Path:
        return self._safe_subdir(project_id, "uploads")

    def _stage_paths(self, project_id: str, area: str) -> tuple[Path, Path, str]:
        if area not in ("audio", "export"):
            raise ValueError(f"Unsupported staging area '{area}'")
        parent_path = self.projects_dir / project_id / area
        generation = f"gen_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
        staging = f".stage_{uuid.uuid4().hex}"
        return parent_path / staging, parent_path / generation, generation

    @contextlib.contextmanager
    def prepared_stage(self, project: SongProject, area: str):
        lease = self._submit(self._project_request("prepare", project))
        with ExitStack() as parents:
            # Retain the shared lock across marker removal and commit handoff.
            control = parents.enter_context(directory_session(self.control_dir))
            parents.enter_context(session_lock(control, project.project_id.casefold() + ".stages.lock", shared=True))
            base = parents.enter_context(self.project_session(project.project_id))
            if base.identity != project._directory_identity:
                raise ValueError("Project directory identity changed before preparation")
            parent = parents.enter_context(base.directory((area,), create=True))
            paths = self._stage_paths(project.project_id, area)
            stage = _PreparedStage(parent, area, lease, paths)
            try:
                yield stage
            finally:
                stage.close()

    def recover_orphan_stages(self) -> int:
        """Drop abandoned render/export stages, skipping live projects on other servers."""
        removed = 0
        with self.root_session() as root, directory_session(self.control_dir) as control:
            for pid in root.names():
                if not _PROJECT_ID_RE.fullmatch(pid):
                    continue
                try:
                    with (session_lock(control, pid.casefold() + ".stages.lock", timeout=0),
                          self.project_session(pid, stable=True) as project,
                          open_session_file(project, "project.json")):
                        for area in ("audio", "export"):
                            try:
                                with project.directory((area,)) as parent:
                                    for name in parent.names():
                                        if not re.fullmatch(r"\.stage_[0-9a-f]{32}", name):
                                            continue
                                        with parent.directory((name,)) as stage:
                                            identity = stage.identity
                                            with session_lock(stage, ".stage.active", timeout=0):
                                                pass
                                        parent.remove(name, expected=identity, recursive=True)
                                        removed += 1
                            except (OSError, ValueError):
                                continue
                except (OSError, ValueError):
                    continue
        return removed

    def write_upload_bytes(self, project_id: str, filename: str, data: bytes, *, expected_directory=None) -> Path:
        clean = Path(filename).name
        if not clean or clean in (".", "..") or clean.startswith(".") or "\x00" in clean:
            raise ValueError(f"Invalid upload filename '{filename}'.")
        with self.project_session(project_id) as base:
            if expected_directory is not None and base.identity != expected_directory:
                raise ValueError("Project directory identity changed before upload")
            write_session_file(base, Path("uploads") / clean, lambda stream: stream.write(data))
        return self.projects_dir / project_id / "uploads" / clean

    def resolve_artifact_path(self, project_id: str, rel_path: str) -> Path:
        if not rel_path or rel_path.startswith(("/", "\\")) or "\x00" in rel_path:
            raise ValueError("Invalid relative artifact path.")
        norm = Path(rel_path)
        if norm.is_absolute() or norm.drive or ".." in norm.parts:
            raise ValueError("Path traversal blocked for artifact path.")
        for part in norm.parts:
            if not part or part in (".", "..") or part.startswith("."):
                raise ValueError(f"Hidden or invalid artifact path segment blocked: '{part}'.")
        root = self.project_dir(project_id)
        candidate = root / norm
        return assert_safe_descendant(root, candidate, allow_equal=False)

    def create_project(
        self,
        blueprint: WishBlueprint,
        variants: dict[str, WishBlueprint | dict[str, Any]] | None = None,
        active_variant: str = "A",
        engine_mode: str = "symbolic_whitebox",
        project_id: str | None = None,
    ) -> SongProject:
        # 1. Validate ALL inputs (blueprint, active_variant, ALL variants, project_id) BEFORE creating any directory!
        validate_blueprint_strict(blueprint)
        explicit_id = project_id is not None and str(project_id).strip() != ""
        validated_explicit_pid = self.validate_project_id(project_id) if explicit_id else ""

        serialized_variants: dict[str, dict[str, Any]] = {}
        if variants:
            if not isinstance(variants, dict):
                raise ValueError("`variants` must be a mapping of variant key -> blueprint.")
            for vk, vb in variants.items():
                if isinstance(vb, WishBlueprint):
                    validate_blueprint_strict(vb)
                    serialized_variants[str(vk)] = vb.to_dict()
                elif isinstance(vb, dict):
                    v_obj = WishBlueprint.from_dict(dict(vb), strict=True)
                    serialized_variants[str(vk)] = v_obj.to_dict()
                else:
                    raise ValueError(f"Invalid variant blueprint payload for '{vk}': expected WishBlueprint or dict.")
        if active_variant not in serialized_variants:
            serialized_variants[active_variant] = blueprint.to_dict()

        pid = validated_explicit_pid if explicit_id else self.generate_project_id(blueprint.title)
        now = utc_now_iso()
        project = SongProject(
            project_id=pid,
            blueprint=blueprint,
            created_at=now,
            updated_at=now,
            revision=1,
            active_variant=active_variant,
            engine_mode=engine_mode,
            variants=serialized_variants,
            artifacts={},
            render_manifests={},
            qa_report={},
            retry_count=0,
            repair_state={},
            instance_id=uuid.uuid4().hex,
        )
        result = self._submit(self._request("create", pid, project=project.to_dict()))
        return self._project_result(result)

    def save_project(
        self,
        project: SongProject,
        *,
        expected_revision: int | None = None,
        allow_unlock_ids: set[str] | None = None,
        history_action: str | None = None,
        summary: str = "",
    ) -> SongProject:
        validate_blueprint_strict(project.blueprint)
        revision = project.revision if expected_revision is None else int(expected_revision)
        if revision < 1 or not project.instance_id:
            raise ValueError("Project save requires a loaded project instance and revision")
        if revision != project.revision:
            raise RevisionConflictError(project.project_id, revision, project.revision)
        result = self._submit(self._project_request(
            "save", project, revision=revision,
            project=project.to_dict(), unlock=sorted(allow_unlock_ids or ()), history_action=history_action,
            summary=summary[:240],
        ))
        saved = self._project_result(result)
        project.__dict__.update(saved.__dict__)
        return project

    def commit_artifacts(self, project: SongProject, *, expected_blueprint_hash: str,
                         stage, updates: dict, expected_engine_mode: str | None = None) -> SongProject:
        descriptor = stage.handoff()
        request = self._project_request(
            "artifact", project,
            hash=expected_blueprint_hash, variant=project.active_variant, engine=expected_engine_mode,
            lease=stage.lease, stage=descriptor, updates=updates,
        )
        return self._project_result(self._submit(request))

    def revoke_release_qualification(self, export_snapshot: SongProject, *,
                                     expected_blueprint_hash: str, reason: str, lease=None) -> SongProject | None:
        seen = export_snapshot.render_manifests.get("export") or {}
        try:
            result = self._submit(self._project_request(
                "revoke", export_snapshot, hash=expected_blueprint_hash,
                variant=export_snapshot.active_variant, generation=seen.get("generation_id"),
                bundle=export_snapshot.artifacts.get("bundle_zip"), reason=reason, lease=lease,
            ))
        except (FileNotFoundError, RevisionConflictError):
            return None
        return self._project_result(result) if result else None

    def load_project(self, project_id: str) -> SongProject:
        from backend._project_transactions import read_project

        with self.project_session(project_id) as session:
            return read_project(session)

    def exists(self, project_id: str) -> bool:
        try:
            self.load_project(project_id)
            return True
        except (FileNotFoundError, ValueError):
            return False

    def delete_project(self, project_id: str) -> bool:
        try:
            project = self.load_project(project_id)
        except FileNotFoundError:
            return False
        result = self._submit(self._project_request("delete", project))
        return result["deleted"]

    def toggle_section_lock(self, project_id: str, section_id: str, locked: bool | None,
                            expected_revision: int | None = None) -> SongProject:
        project = self.load_project(project_id)
        result = self._submit(self._project_request(
            "lock", project, revision=expected_revision, section_id=section_id, locked=locked,
        ))
        return self._project_result(result)

    def list_projects(self) -> list[dict[str, Any]]:
        return self.console_snapshot()["projects"]

    def console_snapshot(self, project_id: str | None = None, *, strict: bool = False) -> dict:
        from backend._project_transactions import read_project

        wanted = self.validate_project_id(project_id) if project_id else None
        records = []
        with self.root_session() as root:
            for child in root.names():
                if child.startswith(("_", ".")):
                    continue
                try:
                    with self.project_session(child, stable=True) as directory:
                        project = read_project(directory)
                        status = evaluate_release_qualification(project, directory=directory)
                        master = project.artifacts.get("master_wav") or "audio/master.wav"
                        try:
                            with open_session_file(directory, master):
                                has_master = True
                        except (OSError, ValueError):
                            has_master = False
                        records.append((self._project_row(project, status, has_master), project))
                except (OSError, ValueError):
                    if strict and wanted and child.casefold() == wanted.casefold():
                        raise
        records.sort(key=lambda record: record[0]["updated_at"], reverse=True)
        selected = next((record for record in records if wanted and
                         record[0]["project_id"].casefold() == wanted.casefold()), None)
        if selected is None and strict:
            raise FileNotFoundError(f"Project '{wanted}' not found")
        if selected is None and records:
            selected = records[0]
        return {"projects": [row for row, _ in records],
                "active_project": self._console_project(*selected) if selected else None}

    def _console_project(self, row: dict, project: SongProject) -> dict:
        payload = project.to_dict()
        payload["artifacts"] = dict(project.artifacts)
        if not row["has_bundle_zip"]:
            payload["artifacts"].pop("bundle_zip", None)
        return {**payload, "release_status": row["release_status"],
                "has_bundle_zip": row["has_bundle_zip"], "has_master_wav": row["has_master_wav"]}

    @staticmethod
    def _project_row(proj: SongProject, rel_qual: dict, has_master: bool) -> dict:
        bp = proj.blueprint
        qa = proj.qa_report or {}
        return (
            {
                "project_id": proj.project_id,
                "revision": proj.revision,
                "title": bp.title,
                "wish_text": bp.wish_text,
                "genre_pack_id": bp.genre_pack_id,
                "language_mode": bp.language_mode,
                "vocal_gender": bp.vocal_gender,
                "bpm": bp.bpm,
                "key_root": bp.key_root,
                "scale_mode": bp.scale_mode,
                "game_loop_mode": bp.game_loop_mode,
                "duration_seconds": bp.duration_seconds(),
                "active_variant": proj.active_variant,
                "engine_mode": proj.engine_mode,
                "created_at": proj.created_at,
                "updated_at": proj.updated_at,
                "qa_passed": qa.get("passed"),
                "qa_score": qa.get("overall_score"),
                "has_master_wav": has_master,
                "has_bundle_zip": bool(rel_qual["qualified"]),
                "release_qualified": bool(rel_qual["qualified"]),
                "release_status": rel_qual,
            }
        )

    def save_persona(self, dna: StyleDNA) -> Path:
        from backend._project_transactions import write_json

        dna.id = self.validate_project_id(dna.id)
        with self.root_session() as root, root.directory(("_personas",), create=True) as pdir:
            write_json(pdir, f"{dna.id}.json", dna.to_dict())
        return self.personas_dir / f"{dna.id}.json"

    def list_personas(self) -> list[StyleDNA]:
        personas = []
        try:
            with self.root_session() as root, root.directory(("_personas",)) as directory:
                for name in sorted(directory.names()):
                    if not name.endswith(".json"):
                        continue
                    try:
                        with open_session_file(directory, name, max_bytes=4 * 1024 * 1024) as stream:
                            personas.append(StyleDNA.from_dict(json.load(stream)))
                    except (OSError, ValueError, KeyError):
                        continue
        except (OSError, ValueError):
            return []
        return personas

    def get_persona(self, dna_id: str) -> StyleDNA | None:
        clean_id = (dna_id or "").strip()
        if not clean_id:
            return None
        try:
            self.validate_project_id(clean_id)
        except ValueError:
            return None
        for dna in self.list_personas():
            if dna.id == clean_id:
                return dna
        return None
