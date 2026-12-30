"""Opt-in ownership checks inside the project commit worker's existing lock."""

import hashlib
import os
import re

from studio_core.dry_ownership import (
    MAX_LEAF_BYTES, OWNER_SCHEMA, generation_id, index_owner, read_index,
    validate_transition,
)
from studio_core.safe_fs import open_session_file


def _marker(manifest):
    if not isinstance(manifest, dict):
        raise ValueError("Malformed dry owner receipt")
    if "dry_owner_schema" not in manifest:
        return None
    value = manifest["dry_owner_schema"]
    if type(value) is not int or value != OWNER_SCHEMA:
        raise ValueError("Unknown committed dry owner schema")
    return value


def _verified_own_leaf(dry, leaf):
    digest = hashlib.sha256()
    size = 0
    with open_session_file(dry, leaf.filename, max_bytes=MAX_LEAF_BYTES) as stream:
        if os.fstat(stream.fileno()).st_nlink != 1:
            raise ValueError("Linked staged dry leaf isn't owned")
        while block := stream.read(1 << 20):
            size += len(block)
            if size > MAX_LEAF_BYTES:
                raise ValueError("Staged dry leaf exceeds its bound")
            digest.update(block)
    if not size or digest.hexdigest() != leaf.sha256:
        raise ValueError("Staged dry leaf doesn't match its receipt")


def _checked_index(audio, manifest, *, stage=None):
    if not isinstance(manifest.get("stems"), dict):
        raise ValueError("Missing dry source track receipts")
    try:
        index = read_index(audio, manifest, stage=stage, expected_tracks=manifest["stems"])
        key = index.mutable_metadata()["key"]
    except (TypeError, KeyError, RecursionError) as exc:
        raise ValueError("Malformed dry owner index") from exc
    if index.version != _marker(manifest) or key != manifest.get("dry_key"):
        raise ValueError("Dry ownership version or source key disagrees with its receipt")
    return index


def _require_owner_dirs(audio, owners):
    # No path comes from JSON: parse_index has reduced owners to generation IDs.
    # Opening the existing pinned sibling directories also rejects unavailable
    # or linked ownership on cold recovery, before any audio sweep.
    for owner in sorted(owners):
        with audio.directory((owner, "dry")):
            pass


def authorize_dry_stage(directory, project, updates, stage):
    """Check the staged edit against the active receipt in the locked project."""
    if updates["scope"] != "audio":
        return
    manifest = updates["manifest"]
    version = _marker(manifest)
    previous = project.render_manifests.get("audio") or {}
    edit = updates.get("dry_owner_edit")
    if version is None:
        # Legacy renderers do not opt in or introduce a new authority.
        if edit is not None or (_marker(previous) is not None and manifest.get("dry_digest")
                                and manifest["dry_digest"] == previous.get("dry_digest")):
            raise ValueError("A dry ownership witness has no versioned index")
        return
    if (stage["area"] != "audio" or manifest.get("engine_mode") != "symbolic_whitebox"
        or previous.get("engine_mode") != "symbolic_whitebox"
        or type(manifest.get("source_revision")) is not int
        or manifest["source_revision"] != project.revision
        or not previous.get("dry_digest") or not manifest.get("dry_digest")
        or not re.fullmatch(r"\.stage_[0-9a-f]{32}", stage["source"])):
        raise ValueError("G6 dry ownership requires a current symbolic stage")
    final = generation_id(stage["target"])
    if manifest.get("generation_id") != final:
        raise ValueError("Dry stage target differs from its audio generation receipt")
    owner = index_owner(manifest)
    with directory.directory(("audio",)) as audio:
        if audio.identity != tuple(stage["parent"]):
            raise ValueError("Dry stage parent identity changed")
        prior = _checked_index(audio, previous)
        if (
            not isinstance(manifest.get("stems"), dict)
            or manifest["stems"].keys() != prior.tracks.keys()
            or manifest.get("dry_key") != previous.get("dry_key")
        ):
            raise ValueError("Dry stage changed its active source or tracks")
        if owner != final:
            if edit is not None:
                raise ValueError("A dry alias cannot carry an edit witness")
            if (owner, manifest["dry_digest"], version) != (
                prior.generation, previous["dry_digest"], prior.version,
            ):
                raise ValueError("Borrowed index isn't the exact active index")
            _require_owner_dirs(audio, prior.owner_roots - {prior.generation})
            return
        if (
            not isinstance(edit, dict)
            or set(edit) != {"track", "source_revision", "source_generation", "prior_index_sha256"}
            or type(edit["source_revision"]) is not int
            or edit["source_revision"] != project.revision
            or edit["source_generation"] != previous.get("generation_id")
            or edit["prior_index_sha256"] != previous["dry_digest"]
            or not isinstance(edit["track"], str)
            or edit["track"] not in prior.tracks
        ):
            raise ValueError("Dry stage lacks its exact authorized edit witness")
        with audio.directory((stage["source"],)) as source:
            if source.identity != tuple(stage["identity"]):
                raise ValueError("Dry stage directory identity changed")
            proposed = _checked_index(audio, manifest, stage=source)
            local_leaves = validate_transition(prior, proposed, final)
            if proposed.tracks[edit["track"]] != local_leaves[0]:
                raise ValueError("New dry leaf isn't the authorized edited track")
            _require_owner_dirs(audio, proposed.owner_roots - {final})
            with source.directory(("dry",)) as dry:
                for leaf in local_leaves:
                    _verified_own_leaf(dry, leaf)


def retained_dry_roots(directory, manifest):
    """Return only same-project dry roots proved by the current index."""
    marker = _marker(manifest)
    if not manifest.get("dry_digest"):
        if marker is not None:
            raise ValueError("Versioned dry owner receipt has no index digest")
        return frozenset()
    # Checking the index also detects absent or damaged version metadata; no
    # destructive audio sweep is safe when current reachability is unknown.
    with directory.directory(("audio",)) as audio:
        index = _checked_index(audio, manifest)
        _require_owner_dirs(audio, index.owner_roots - {index.generation})
        return index.owner_roots
