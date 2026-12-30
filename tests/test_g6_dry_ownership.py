"""G6 owner-index slice: tiny synthetic leaf bytes, no real media or routes."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest

from studio_core.dry_ownership import (
    DryLeaf, open_leaves, parse_index, read_index, validate_transition,
)
from studio_core.safe_fs import directory_session


A = "gen_20261216_000001_00000001"
B = "gen_20261216_000002_00000002"
VOCAL = b"synthetic old vocal"
DRUMS = b"synthetic dry drums"
EDIT = b"synthetic edited vocal"
TAKE = b"synthetic retained take"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(meta):
    return json.dumps(meta, sort_keys=True, separators=(",", ":")).encode()


def legacy():
    return {"key": digest(b"synthetic dry key"),
            "files": {"vocal": digest(VOCAL), "drums": digest(DRUMS)},
            "takes": {"vocal:verse": [digest(TAKE)]}, "kicks": [0, 100]}


def moved():
    return {**legacy(), "files": {"vocal": digest(EDIT), "drums": digest(DRUMS)},
            "owner_schema": 1, "track_owners": {"vocal": B, "drums": A},
            "take_owners": {digest(TAKE): A}}


def parsed(meta, generation):
    raw = encode(meta)
    return parse_index(raw, generation, digest(raw))


class DryOwnershipIndexTest(unittest.TestCase):
    def test_legacy_index_uses_single_owner_without_new_fields(self):
        meta = {**legacy(), "punch_edges": {"vocal:verse": "dGVzdC1lZGdl"}}
        original = parsed(meta, A)
        self.assertNotIn("dGVzdC1lZGdl", repr(original))
        self.assertIsNone(original.version)
        self.assertEqual(original.owner_roots, {A})
        self.assertEqual(original.tracks["vocal"], DryLeaf(A, "vocal.wav", digest(VOCAL)))
        self.assertEqual(original.clips[digest(TAKE)].owner, A)
        detached = original.mutable_metadata()
        detached["files"].clear()
        self.assertEqual(original.mutable_metadata(), meta)
        raw = encode(meta)
        with self.assertRaisesRegex(ValueError, "requires immutable bytes"):
            parse_index(bytearray(raw), A, digest(raw))

    def test_transition_uses_one_new_track_and_exact_borrowed_leaves(self):
        old = parsed(legacy(), A)
        proposed = parsed(moved(), B)
        self.assertEqual(proposed.owner_roots, {A, B})
        self.assertEqual(validate_transition(old, proposed, B),
                         (DryLeaf(B, "vocal.wav", digest(EDIT)),))
        wrong = moved()
        wrong["files"]["drums"] = digest(EDIT)
        with self.assertRaises(ValueError):
            validate_transition(old, parsed(wrong, B), B)

    def test_owner_map_binds_exact_track_and_take_sets(self):
        for changed in ({**moved(), "track_owners": {"vocal": B}},
                        {**moved(), "take_owners": {}},
                        {**moved(), "owner_schema": True},
                        {**moved(), "kicks": [False]},
                        {**moved(), "key": "not a digest"},
                        {**legacy(), "track_owners": {}}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                parsed(changed, B)
        raw = encode(legacy())
        with self.assertRaises(ValueError):
            parse_index(raw, A, digest(raw), expected_tracks=("bass", "vocal"))
        repeated = raw[:-1] + b',"kicks":[]}'
        with self.assertRaisesRegex(ValueError, "Duplicate dry index key"):
            parse_index(repeated, A, digest(repeated))

    @unittest.skipUnless(os.name == "posix", "POSIX hard-link witness")
    def test_multiply_linked_physical_leaf_is_not_owned(self):
        raw = encode(legacy())
        with tempfile.TemporaryDirectory() as folder:
            audio = Path(folder)
            dry = audio / A / "dry"
            dry.mkdir(parents=True)
            (dry / "vocal.wav").write_bytes(VOCAL)
            (dry / "index.json").write_bytes(raw)
            os.link(dry / "vocal.wav", dry / "second_name.wav")
            manifest = {"generation_id": A, "generation_dir": "audio/" + A,
                        "dry_digest": digest(raw)}
            with directory_session(audio) as session:
                idx = read_index(session, manifest)
                with open_leaves(session, idx, (idx.tracks["vocal"],)) as read:
                    with self.assertRaisesRegex(ValueError, "Linked dry file"):
                        read(idx.tracks["vocal"])

    def test_selected_physical_leaf_read_checks_exact_independent_bytes(self):
        raw = encode(moved())
        with tempfile.TemporaryDirectory() as folder:
            audio = Path(folder)
            old, new = audio / A / "dry", audio / B / "dry"
            old.mkdir(parents=True)
            new.mkdir(parents=True)
            (old / "drums.wav").write_bytes(DRUMS)
            (new / "vocal.wav").write_bytes(EDIT)
            (new / "index.json").write_bytes(raw)
            manifest = {"generation_id": B, "generation_dir": "audio/" + B,
                        "dry_generation": B, "dry_digest": digest(raw)}
            with directory_session(audio) as session:
                idx = read_index(session, manifest, expected_tracks=("vocal", "drums"))
                with open_leaves(session, idx, idx.tracks.values()) as read:
                    self.assertEqual(read(idx.tracks["drums"]), DRUMS)
                    self.assertEqual(read(idx.tracks["vocal"]), EDIT)
                with open_leaves(session, idx, (idx.tracks["drums"],)) as read:
                    with self.assertRaises(ValueError):
                        read(idx.tracks["vocal"])
                    (old / "drums.wav").write_bytes(EDIT)
                    with self.assertRaises(ValueError):
                        read(idx.tracks["drums"])


if __name__ == "__main__":
    unittest.main()
