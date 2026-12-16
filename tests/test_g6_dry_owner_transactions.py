"""G6 worker witnesses use only identified temporary synthetic audio stages."""

import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import soundfile as sf

from backend.project_store import ProjectStore, render_commit_updates
from studio_core.dry_ownership import open_leaves, read_index
from studio_core.models import LyricToken, SectionSpec, WishBlueprint, compute_blueprint_hash
from studio_core.safe_fs import safe_write_bytes_atomic


RATE = 16000
ENGINE = "symbolic_whitebox"
UNRELATED = "gen_20261216_010101_fedcba98"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


KEY = sha(b"synthetic dry source identity")


def wav(amplitude, subtype="FLOAT"):
    stream = io.BytesIO()
    samples = np.tile([amplitude, -amplitude], (64, 1))
    sf.write(stream, samples, RATE, format="WAV", subtype=subtype)
    return stream.getvalue()


def index_bytes(metadata):
    return json.dumps(metadata, sort_keys=True, separators=(",", ":")).encode()


class DryOwnerTransactionTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        context = patch.dict(os.environ, {"MUSEWISH_CONTROL_DIR": str(root / "control")})
        context.start()
        self.addCleanup(context.stop)
        self.store = ProjectStore(root / "projects")
        bp = WishBlueprint("Synthetic G6 owner fixture", "temporary same-project audio", bpm=120, sections=[
            SectionSpec("v", "Verse", "Synthetic Verse", 1, lyrics_lines=["雨"], lyric_tokens=[
                LyricToken("雨", beat_start=.2, duration_beats=1.5, midi_pitch=69)])])
        self.p = self.store.create_project(bp, project_id="g6_owner_fixture")
        self.project_root = self.store.projects_dir / self.p.project_id
        self.vocal = wav(.1)
        self.drums = wav(.2)
        self.edited = wav(.3)
        self.take = wav(.4)
        self.wet = wav(.08, "PCM_16")

    def _write(self, stage, name, raw):
        safe_write_bytes_atomic(stage.path, name, raw)

    def _receipt(self, project, stage, owner, index_hash, *, versioned=False):
        gen = stage.generation
        stem = {"sha256": sha(self.wet), "size": len(self.wet)}
        result = {
            "generation_id": gen, "generation_dir": "audio/" + gen,
            "dry_generation": owner, "dry_digest": index_hash, "dry_key": KEY,
            "source_revision": project.revision, "active_variant": project.active_variant,
            "engine_mode": ENGINE, "sample_rate": RATE,
            "blueprint_hash": compute_blueprint_hash(project.blueprint),
            "master": dict(stem), "stems": {name: dict(stem) for name in ("vocal", "drums")},
        }
        if versioned:
            result["dry_owner_schema"] = 1
        return result

    def _updates(self, project, stage, owner, index_hash, *, versioned=False):
        for path in ("master.wav", "stems/vocal.wav", "stems/drums.wav"):
            self._write(stage, path, self.wet)
        receipt = self._receipt(project, stage, owner, index_hash, versioned=versioned)
        updates = render_commit_updates(
            {"stem_wavs": {"vocal": "vocal.wav", "drums": "drums.wav"}},
            receipt, "audio/" + stage.generation, ENGINE, None)
        previous = project.render_manifests.get("audio")
        if previous:
            updates["artifacts"]["master_compare_wav"] = previous["generation_dir"] + "/master.wav"
        return updates

    def _commit(self, project, stage, updates):
        return self.store.commit_artifacts(
            project, expected_blueprint_hash=compute_blueprint_hash(project.blueprint),
            stage=stage, updates=updates)

    def _legacy(self):
        with self.store.prepared_stage(self.p, "audio") as stage:
            metadata = {"key": KEY, "files": {"vocal": sha(self.vocal), "drums": sha(self.drums)},
                        "kicks": [0, 20]}
            raw = index_bytes(metadata)
            self._write(stage, "dry/vocal.wav", self.vocal)
            self._write(stage, "dry/drums.wav", self.drums)
            self._write(stage, "dry/index.json", raw)
            return self._commit(self.p, stage, self._updates(self.p, stage, stage.generation, sha(raw)))

    def _edit(self, project, *, override=None, other_owner=None, wrong_bytes=False, wrong_stage=False):
        old = project.render_manifests["audio"]
        with self.store.prepared_stage(project, "audio") as stage:
            gen = stage.generation
            take = sha(self.take)
            metadata = {
                "key": KEY, "files": {"vocal": sha(self.edited), "drums": sha(self.drums)}, "kicks": [0, 20],
                "takes": {"vocal:v": [take]}, "owner_schema": 1,
                "track_owners": {"vocal": gen, "drums": other_owner or old["dry_generation"]},
                "take_owners": {take: gen},
            }
            raw = index_bytes(metadata)
            self._write(stage, "dry/index.json", raw)
            self._write(stage, "dry/vocal.wav", self.vocal if wrong_bytes else self.edited)
            self._write(stage, "dry/take_" + take + ".wav", self.take)
            updates = self._updates(project, stage, gen, sha(raw), versioned=True)
            updates["dry_owner_edit"] = {
                "track": "vocal", "source_revision": project.revision,
                "source_generation": old["generation_id"], "prior_index_sha256": old["dry_digest"],
                **(override or {}),
            }
            if wrong_stage:
                handoff = stage.handoff

                def other_identity():
                    descriptor = handoff()
                    volume, leaf = descriptor["identity"]
                    return {**descriptor, "identity": (volume + 1, leaf)}

                with patch.object(stage, "handoff", side_effect=other_identity):
                    return self._commit(project, stage, updates)
            return self._commit(project, stage, updates)

    def _alias(self, project, *, different_index=False, edit=False):
        previous = project.render_manifests["audio"]
        with self.store.prepared_stage(project, "audio") as stage:
            digest = sha(b"synthetic different index") if different_index else previous["dry_digest"]
            updates = self._updates(project, stage, previous["dry_generation"], digest, versioned=True)
            if edit:
                updates["dry_owner_edit"] = {"track": "vocal"}
            return self._commit(project, stage, updates)

    def _assert_not_published(self, old):
        current = self.store.load_project(old.project_id)
        self.assertEqual(current.revision, old.revision)
        self.assertEqual(current.render_manifests["audio"], old.render_manifests["audio"])
        path = self.project_root / current.artifacts["master_wav"]
        self.assertEqual(path.read_bytes(), self.wet)
        self.assertFalse(any(x.name.startswith(".stage_") for x in (self.project_root / "audio").iterdir()))

    def test_locked_alias_retains_same_project_direct_leaves_not_kept_by_compare(self):
        original = self._legacy()
        cold_owner = original.render_manifests["audio"]["generation_id"]
        edited = self._edit(original)
        edit_owner = edited.render_manifests["audio"]["generation_id"]
        prior_alias = self._alias(edited)
        trash = self.project_root / "audio" / UNRELATED
        trash.mkdir()
        current = self._alias(prior_alias)
        active = current.render_manifests["audio"]
        self.assertEqual(current.revision, original.revision + 3)
        self.assertEqual(active["dry_generation"], edit_owner)
        self.assertEqual(current.artifacts["master_compare_wav"],
                         prior_alias.render_manifests["audio"]["generation_dir"] + "/master.wav")
        self.assertFalse(any(cold_owner in artifact for artifact in current.artifacts.values()))
        self.assertFalse(trash.exists())
        self.assertFalse((self.project_root / active["generation_dir"] / "dry").exists())
        with self.store.project_session(current.project_id, stable=True) as project:
            with project.directory(("audio",)) as audio:
                idx = read_index(audio, active, expected_tracks=("vocal", "drums"))
                self.assertEqual(idx.owner_roots, {cold_owner, edit_owner})
                leaves = idx.tracks["vocal"], idx.tracks["drums"], idx.clips[sha(self.take)]
                with open_leaves(audio, idx, leaves) as read:
                    self.assertEqual(tuple(read(x) for x in leaves), (self.edited, self.drums, self.take))

    def test_wrong_track_or_source_witness_cannot_publish(self):
        original = self._legacy()
        for override in ({"track": "drums"}, {"source_revision": original.revision + 1},
                         {"source_generation": UNRELATED}, {"prior_index_sha256": sha(b"different index")}):
            with self.subTest(override=override), self.assertRaisesRegex(ValueError, "authorized edit"):
                self._edit(original, override=override)
            self._assert_not_published(original)

    def test_borrow_requires_exact_predecessor_even_for_same_leaf_bytes(self):
        original = self._legacy()
        safe_write_bytes_atomic(self.project_root / "audio", UNRELATED + "/dry/drums.wav", self.drums)
        with self.assertRaisesRegex(ValueError, "committed predecessor"):
            self._edit(original, other_owner=UNRELATED)
        self._assert_not_published(original)

    def test_checks_physical_stage_identity_and_local_leaf_sha(self):
        original = self._legacy()
        with self.assertRaisesRegex(ValueError, "stage directory identity changed"):
            self._edit(original, wrong_stage=True)
        self._assert_not_published(original)
        with self.assertRaisesRegex(ValueError, "Staged dry leaf doesn't match"):
            self._edit(original, wrong_bytes=True)
        self._assert_not_published(original)

    def test_alias_cannot_replace_its_index_or_carry_an_edit_witness(self):
        edited = self._edit(self._legacy())
        with self.assertRaisesRegex(ValueError, "exact active index"):
            self._alias(edited, different_index=True)
        self._assert_not_published(edited)
        with self.assertRaisesRegex(ValueError, "cannot carry an edit witness"):
            self._alias(edited, edit=True)
        self._assert_not_published(edited)

    def test_unreadable_index_defers_audio_but_not_export_sweep(self):
        original = self._legacy()
        edited = self._edit(original)
        current_dir = self.project_root / edited.render_manifests["audio"]["generation_dir"]
        safe_write_bytes_atomic(current_dir / "dry", "index.json", b"unknown temporary synthetic index")
        audio_trash = self.project_root / "audio" / UNRELATED
        audio_trash.mkdir()
        export_trash = self.project_root / "export" / UNRELATED
        export_trash.mkdir(parents=True)
        previous_rev = edited.revision
        saved = self.store.save_project(edited)
        self.assertEqual(saved.revision, previous_rev + 1)
        self.assertTrue(audio_trash.is_dir())
        self.assertFalse(export_trash.exists())
        self.assertTrue((self.project_root / original.render_manifests["audio"]["generation_dir"]).is_dir())


if __name__ == "__main__":
    unittest.main()
