"""Actual borrowed synthetic WAVs, not mocks of the reader or Flow handoff."""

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
from studio_core.audio.live_recorder import read_dry
from studio_core.audio.remix import DryCache, _verify_inputs, remix_source
from studio_core.dry_ownership import DryOwnershipVersionError
from studio_core.export.export_suite import REQUIRED_STEM_NAMES, build_render_credential
from studio_core.export.open_protocols import export_flow
from studio_core.export.storyboard_grid import impacts, storyboard
from studio_core.models import LyricToken, SectionSpec, WishBlueprint, compute_blueprint_hash
from studio_core.safe_fs import directory_session, safe_read_bytes, safe_write_bytes_atomic


RATE = 16000
FRAMES = 2 * RATE
TRACKS = REQUIRED_STEM_NAMES
ENGINE = "symbolic_whitebox"
KICKS = [0, 240, 1000]


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pcm(raw, dtype="float32"):
    return sf.read(io.BytesIO(raw), dtype=dtype, always_2d=True)[0]


def wav(strength, onset, *, subtype="FLOAT"):
    wave = np.zeros((FRAMES, 2), dtype=np.float32)
    start = round(RATE * onset)
    width = RATE // 18
    wave[start:start + width, 0] = strength
    wave[start:start + width, 1] = -strength * .75
    f = io.BytesIO()
    sf.write(f, wave, RATE, format="WAV", subtype=subtype)
    return f.getvalue()


def encoded(metadata):
    return json.dumps(metadata, sort_keys=True, separators=(",", ":")).encode()


class DryOwnerReadersTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        ctx = patch.dict(os.environ, {"MUSEWISH_CONTROL_DIR": str(self.root / "control")})
        ctx.start()
        self.addCleanup(ctx.stop)
        self.store = ProjectStore(self.root / "projects")
        self.flow_root = self.root / "flow"
        self.flow_root.mkdir()
        bp = WishBlueprint("Synthetic owner reader", "local witnessed waveform", bpm=120, time_sig="6/8", sections=[
            SectionSpec("v", "Verse", "Synthetic Verse", 1, lyrics_lines=["雨"],
                        lyric_tokens=[LyricToken("雨", beat_start=.2, duration_beats=1.5, midi_pitch=69)])])
        self.project = self.store.create_project(bp, project_id="g6_reader_fixture")
        self.project_root = self.store.projects_dir / self.project.project_id
        with remix_source(None, None):
            self.key = DryCache(None, self.project.blueprint, RATE, .04, False).key
        self.wet = wav(.09, .2, subtype="PCM_16")
        self.original = {n: wav(.12 + i * .06, .20 + i * .18) for i, n in enumerate(TRACKS)}
        self.vocal = wav(.6, .85)
        self.first_clip = wav(.35, .45)
        self.second_clip = wav(.55, .78)
        self.legacy = self._publish_legacy(self.project)
        self.edited = self._publish_owned(self.legacy)
        self.current = self._publish_alias(self.edited)
        self.cred = self.current.render_manifests["audio"]
        self.active_root = self.project_root / self.cred["generation_dir"]
        self.early_root = self.project_root / self.legacy.render_manifests["audio"]["generation_dir"]

    def _updates(self, p, stage, owner, index_hash, *, schema=None):
        for path in ("master.wav", *(f"stems/{name}.wav" for name in TRACKS)):
            safe_write_bytes_atomic(stage.path, path, self.wet)
        manifest = build_render_credential(
            p.blueprint, stage.path, engine_mode=ENGINE, sample_rate=RATE,
            generation_id=stage.generation, active_variant=p.active_variant)
        rel = "audio/" + stage.generation
        manifest.update(generation_dir=rel, dry_generation=owner, dry_key=self.key,
                        dry_digest=index_hash, source_revision=p.revision)
        if schema is not None:
            manifest["dry_owner_schema"] = schema
        return render_commit_updates({"stem_wavs": dict.fromkeys(TRACKS, "synthetic")},
                                     manifest, rel, ENGINE, None)

    def _commit(self, p, stage, updates):
        return self.store.commit_artifacts(
            p, expected_blueprint_hash=compute_blueprint_hash(p.blueprint), stage=stage, updates=updates)

    def _publish_legacy(self, p):
        with self.store.prepared_stage(p, "audio") as stage:
            index = {"key": self.key, "kicks": KICKS, "files": {n: sha(v) for n, v in self.original.items()},
                     "takes": {"vocal:v": [sha(self.first_clip)]}}
            for name, raw in self.original.items():
                safe_write_bytes_atomic(stage.path, "dry/" + name + ".wav", raw)
            safe_write_bytes_atomic(stage.path, "dry/take_" + sha(self.first_clip) + ".wav", self.first_clip)
            raw = encoded(index)
            safe_write_bytes_atomic(stage.path, "dry/index.json", raw)
            return self._commit(p, stage, self._updates(p, stage, stage.generation, sha(raw)))

    def _publish_owned(self, p):
        old = p.render_manifests["audio"]
        with self.store.prepared_stage(p, "audio") as stage:
            owner = stage.generation
            metadata = {
                "key": self.key, "kicks": KICKS, "owner_schema": 1,
                "files": {**{n: sha(v) for n, v in self.original.items()}, "vocal": sha(self.vocal)},
                "track_owners": {**dict.fromkeys(TRACKS, old["dry_generation"]), "vocal": owner},
                "takes": {"vocal:v": [sha(self.first_clip), sha(self.second_clip)]},
                "take_owners": {sha(self.first_clip): old["dry_generation"], sha(self.second_clip): owner},
            }
            encoded_idx = encoded(metadata)
            for rel, raw in (("index.json", encoded_idx), ("vocal.wav", self.vocal),
                             ("take_" + sha(self.second_clip) + ".wav", self.second_clip)):
                safe_write_bytes_atomic(stage.path, "dry/" + rel, raw)
            updates = self._updates(p, stage, owner, sha(encoded_idx), schema=1)
            updates["dry_owner_edit"] = {"track": "vocal", "source_revision": p.revision,
                                          "source_generation": old["generation_id"],
                                          "prior_index_sha256": old["dry_digest"]}
            return self._commit(p, stage, updates)

    def _publish_alias(self, p):
        old = p.render_manifests["audio"]
        with self.store.prepared_stage(p, "audio") as stage:
            updates = self._updates(p, stage, old["dry_generation"], old["dry_digest"], schema=1)
            return self._commit(p, stage, updates)

    def test_recording_uses_selected_physical_track_and_both_take_owners(self):
        self.assertFalse((self.active_root / "dry").exists())
        got, meta = read_dry(self.active_root, self.cred, "vocal")
        np.testing.assert_array_equal(got, pcm(self.vocal))
        self.assertEqual(meta["kicks"], KICKS)
        for n, physical in ((1, self.first_clip), (2, self.second_clip)):
            got, _ = read_dry(self.active_root, self.cred, "vocal", "vocal:v", n)
            np.testing.assert_array_equal(got, pcm(physical))
        safe_write_bytes_atomic(self.early_root, "dry/take_" + sha(self.first_clip) + ".wav", self.second_clip)
        with self.assertRaisesRegex(ValueError, "Dry leaf changed"):
            read_dry(self.active_root, self.cred, "vocal", "vocal:v", 1)
        got, _ = read_dry(self.active_root, self.cred, "vocal", "vocal:v", 2)
        np.testing.assert_array_equal(got, pcm(self.second_clip))

    def test_remix_numeric_read_preserves_pcm_kicks_and_rejects_absent_declaration(self):
        key, owner, wet, dry, edits, kicks = _verify_inputs(
            self.active_root, self.cred, dict.fromkeys(TRACKS), FRAMES, missing=("bass",))
        self.assertEqual((key, owner, kicks), (self.key, self.cred["dry_generation"], KICKS))
        self.assertEqual(wet, dict.fromkeys(TRACKS, self.wet))
        np.testing.assert_array_equal(dry, pcm(self.vocal))
        np.testing.assert_array_equal(edits["bass"], pcm(self.original["bass"], "float64"))
        hidden = dict(self.cred)
        hidden.pop("dry_owner_schema")
        with self.assertRaises(DryOwnershipVersionError):
            read_dry(self.active_root, hidden, "vocal")
        with self.assertRaises(DryOwnershipVersionError):
            _verify_inputs(self.active_root, hidden, dict.fromkeys(TRACKS), FRAMES)
        with self.assertRaises(DryOwnershipVersionError):
            read_dry(self.active_root, {**self.cred, "dry_owner_schema": True}, "vocal")

    def test_safe_restore_materializes_verified_legacy_leaves_without_an_owner_alias(self):
        scratch = self.root / "materialized"
        scratch.mkdir()
        with directory_session(scratch) as target, remix_source(self.active_root, self.cred):
            cache = DryCache(target, self.current.blueprint, RATE, .04, False)
            stems, kicks = cache.restore(TRACKS, FRAMES)
            self.assertTrue(cache.hit)
            self.assertIsNone(cache.dry_generation)
            raw = safe_read_bytes(scratch, "dry/index.json")
            meta = json.loads(raw)
            self.assertEqual(cache.digest, sha(raw))
            self.assertEqual(kicks, KICKS)
            self.assertFalse({"owner_schema", "track_owners", "take_owners"} & meta.keys())
            self.assertEqual(meta["takes"]["vocal:v"], [sha(self.first_clip), sha(self.second_clip)])
            for name in TRACKS:
                content = self.vocal if name == "vocal" else self.original[name]
                self.assertEqual(safe_read_bytes(scratch, "dry/" + name + ".wav"), content)
                np.testing.assert_array_equal(stems[name], pcm(content))

    def test_flow_uses_pinned_current_wet_master_and_physical_borrowed_peaks(self):
        # The sidecar without audio still uses exactly the legacy score clock.
        grid = storyboard(self.current.blueprint)
        expected = sorted(set(impacts(self.original["drums"])) | set(impacts(self.original["bass"])))
        self.assertGreater(len(expected), 1)
        self.assertEqual(grid["impact_peaks_ms"], [])
        project = export_flow(self.store, self.current.project_id, self.flow_root, "borrowed")
        target = self.flow_root / "borrowed"
        self.assertFalse(project["quote_budget"]["approved_by_user"])
        self.assertEqual(safe_read_bytes(target, "vocal_dry.wav"), self.vocal)
        self.assertEqual(safe_read_bytes(target, "bgm_master.wav"), self.wet)
        flowed = json.loads(safe_read_bytes(target, "beat_grid_storyboard.json"))
        self.assertEqual(flowed["time_sig"], "6/8")
        self.assertEqual(flowed.pop("impact_peaks_ms"), expected)
        self.assertEqual(flowed, {k: v for k, v in grid.items() if k != "impact_peaks_ms"})
        safe_write_bytes_atomic(self.early_root, "dry/drums.wav", self.original["bass"])
        with self.assertRaisesRegex(ValueError, "Dry leaf changed"):
            export_flow(self.store, self.current.project_id, self.flow_root, "changed")
        self.assertFalse((self.flow_root / "changed").exists())


if __name__ == "__main__":
    unittest.main()
