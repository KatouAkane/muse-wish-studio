"""Authenticated direct dry-leaf ownership within one pinned project/audio directory.

No disk or path capability comes from JSON. Readers hash the bytes they use.
The commit worker separately authorizes any borrowed leaf against its exact
predecessor under the existing project lock.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Iterable, Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from types import MappingProxyType

from .safe_fs import open_session_file


MAX_INDEX_BYTES = 1 << 20
MAX_LEAF_BYTES = 512 << 20
MAX_TRACKS = 24
MAX_OPEN_OWNERS = MAX_TRACKS + 3
OWNER_SCHEMA = 1
_GENERATION = re.compile(r"gen_[0-9]{8}_[0-9]{6}_[a-f0-9]{8}")
_TRACK = re.compile(r"[a-zA-Z0-9_-]{1,40}")
_SHA = re.compile(r"[0-9a-f]{64}")


def _match(value, pattern, label):
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise ValueError("Invalid dry " + label)
    return value


def generation_id(value):
    return _match(value, _GENERATION, "generation")


def _digest(value):
    return _match(value, _SHA, "digest")


def _track(value):
    return _match(value, _TRACK, "track")


def _object(value, label):
    if not isinstance(value, dict):
        raise ValueError("Invalid dry " + label)
    return value


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate dry index key")
        result[key] = value
    return result


def _open_is_unique(stream):
    # safe_fs already rejects symlinks, nonregular files, and path escapes.
    # A multiply linked regular file isn't a frozen app-owned leaf either.
    if os.fstat(stream.fileno()).st_nlink != 1:
        raise ValueError("Linked dry file isn't an owned leaf")


def _read_verified(directory, name, digest, limit):
    with open_session_file(directory, name, max_bytes=limit) as stream:
        _open_is_unique(stream)
        raw = stream.read(limit + 1)
    if not 0 < len(raw) <= limit or hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Dry " + ("index" if name == "index.json" else "leaf") + " changed")
    return raw


@dataclass(frozen=True)
class DryLeaf:
    owner: str
    filename: str
    sha256: str


@dataclass(frozen=True)
class DryIndex:
    generation: str
    version: int | None
    tracks: Mapping[str, DryLeaf]
    clips: Mapping[str, DryLeaf]
    # Metadata such as retained take order and boundary samples remains in its
    # existing codec; callers request a detached copy, never mutate this view.
    _raw: bytes = field(repr=False)

    @property
    def owner_roots(self):
        return frozenset((self.generation, *(x.owner for x in self.tracks.values()),
                          *(x.owner for x in self.clips.values())))

    def mutable_metadata(self):
        return json.loads(self._raw)


def parse_index(raw: bytes, generation: str, digest: str,
                expected_tracks: Iterable[str] | None = None) -> DryIndex:
    generation_id(generation)
    if not isinstance(raw, bytes):
        raise ValueError("Dry index requires immutable bytes")
    if not 0 < len(raw) <= MAX_INDEX_BYTES or hashlib.sha256(raw).hexdigest() != _digest(digest):
        raise ValueError("Dry index changed")
    meta = _object(json.loads(raw, object_pairs_hook=_unique_object), "index")
    _digest(meta.get("key"))
    kicks = meta.get("kicks")
    if not isinstance(kicks, list) or any(type(kick) is not int or kick < 0 for kick in kicks):
        raise ValueError("Invalid dry kick markers")
    files = _object(meta.get("files"), "track digests")
    if not 0 < len(files) <= MAX_TRACKS or (
        expected_tracks is not None and files.keys() != set(expected_tracks)
    ):
        raise ValueError("Dry track list changed")
    # Bound the 3-take rows by the authenticated, byte-bounded index.
    grouped = _object(meta.get("takes", {}), "take table")
    clips = set()
    for name, row in grouped.items():
        if not isinstance(name, str) or not isinstance(row, list) or len(row) > 3:
            raise ValueError("Invalid dry take")
        clips.update(_digest(digest) for digest in row)
    version = meta.get("owner_schema")
    if version is None:
        if any(key in meta for key in ("owner_schema", "track_owners", "take_owners")):
            raise ValueError("Unversioned dry owner table")
        track_owners = dict.fromkeys(files, generation)
        take_owners = dict.fromkeys(clips, generation)
    else:
        if type(version) is not int or version != OWNER_SCHEMA:
            raise ValueError("Unknown dry owner schema")
        track_owners = _object(meta.get("track_owners"), "track owners")
        take_owners = _object(meta.get("take_owners", {}), "take owners")
        if track_owners.keys() != files.keys() or take_owners.keys() != clips:
            raise ValueError("Dry owner table differs from its leaves")
    track_leaves = {_track(name): DryLeaf(generation_id(track_owners[name]),
                                               name + ".wav", _digest(digest))
                    for name, digest in files.items()}
    take_leaves = {digest: DryLeaf(generation_id(take_owners[digest]),
                                  "take_" + digest + ".wav", digest)
                   for digest in clips}
    return DryIndex(generation, version, MappingProxyType(track_leaves),
                    MappingProxyType(take_leaves), raw)


def index_owner(manifest: Mapping):
    generation = generation_id(manifest.get("generation_id"))
    if manifest.get("generation_dir") != "audio/" + generation:
        raise ValueError("Invalid dry generation receipt")
    owner = manifest.get("dry_generation")
    return generation if owner is None else generation_id(owner)


def read_index(audio, manifest: Mapping, *, stage=None,
               expected_tracks: Iterable[str] | None = None) -> DryIndex:
    """Read same-project audio; stage, if set, is a caller-authenticated directory handle."""
    owner = index_owner(manifest)
    with ExitStack() as stack:
        generation = stage if stage is not None else stack.enter_context(audio.directory((owner,)))
        dry = stack.enter_context(generation.directory(("dry",)))
        # parse_index performs the single full hash of this byte-bounded index.
        with open_session_file(dry, "index.json", max_bytes=MAX_INDEX_BYTES) as stream:
            _open_is_unique(stream)
            raw = stream.read(MAX_INDEX_BYTES + 1)
        return parse_index(raw, owner, manifest.get("dry_digest"), expected_tracks)


def validate_transition(previous: DryIndex, proposed: DryIndex, final: str):
    """Require every borrowed leaf to remain exactly in the predecessor."""
    if proposed.version != OWNER_SCHEMA or proposed.generation != generation_id(final):
        raise ValueError("Invalid dry ownership transition")
    if previous.tracks.keys() != proposed.tracks.keys():
        raise ValueError("Dry track list changed")
    def validate(before, after):
        locals_ = tuple(leaf for leaf in after.values() if leaf.owner == final)
        if any(leaf.owner != final and before.get(name) != leaf for name, leaf in after.items()):
            raise ValueError("Dry borrowed leaf isn't in the committed predecessor")
        return locals_
    tracks = validate(previous.tracks, proposed.tracks)
    takes = validate(previous.clips, proposed.clips)
    if len(tracks) != 1 or len(takes) > 1:
        raise ValueError("Unexpected number of newly owned dry leaves")
    return tracks + takes


@contextmanager
def open_leaves(audio, index: DryIndex, leaves: Iterable[DryLeaf]):
    """Anchor only used owners once. Use the yielded reader with trusted index leaves."""
    requested = frozenset(leaves)
    if not requested.issubset({*index.tracks.values(), *index.clips.values()}):
        raise ValueError("Dry read is outside the authenticated leaves")
    owners = sorted({leaf.owner for leaf in requested})
    if len(owners) > MAX_OPEN_OWNERS:
        raise ValueError("Too many dry owners for one read")
    with ExitStack() as pins:
        directories = {}
        for owner in owners:
            generation = pins.enter_context(audio.directory((owner,)))
            directories[owner] = pins.enter_context(generation.directory(("dry",)))
        def read(leaf, limit=MAX_LEAF_BYTES):
            if leaf not in requested or type(limit) is not int or not 1 <= limit <= MAX_LEAF_BYTES:
                raise ValueError("Dry read is outside the requested ownership or size")
            return _read_verified(directories[leaf.owner], leaf.filename, leaf.sha256, limit)
        yield read


class DryOwnershipVersionError(ValueError):
    """Do not reinterpret a versioned or inconsistent index as single-owner."""


def active_owner_version(manifest: Mapping):
    if "dry_owner_schema" not in manifest:
        return None
    value = manifest["dry_owner_schema"]
    if type(value) is not int or value != OWNER_SCHEMA:
        raise DryOwnershipVersionError("Unknown active dry ownership version")
    return value


def require_legacy_index(meta):
    if any(key in meta for key in ("owner_schema", "track_owners", "take_owners")):
        raise DryOwnershipVersionError("Versioned dry ownership requires an active declaration")


def read_active_index(audio, manifest: Mapping, *, expected_tracks: Iterable[str] | None = None) -> DryIndex:
    """Check active receipt/index agreement before a consumer can borrow leaves."""
    version = active_owner_version(manifest)
    index = read_index(audio, manifest, expected_tracks=expected_tracks)
    if index.version != version:
        raise DryOwnershipVersionError("Active dry ownership declaration differs from its index")
    if version is not None and index.mutable_metadata()["key"] != manifest.get("dry_key"):
        raise ValueError("Active dry source key differs from its receipt")
    return index


def read_owned_take(audio, index: DryIndex, digest: str, limit=MAX_LEAF_BYTES):
    leaf = index.clips.get(digest)
    if leaf is None:
        raise ValueError("Take is outside the authenticated dry ownership")
    with open_leaves(audio, index, (leaf,)) as read:
        return read(leaf, limit)
