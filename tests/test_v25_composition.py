"""v2.5 composition, metrical timing, multilingual lyric fitting and pack checks."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from tests.parallel_suite import load_tests
from pathlib import Path

from fastapi.testclient import TestClient

import studio_cli
from backend.app import create_app
from studio_core.audio.offline_synth import render_blueprint_stems_and_master
from studio_core.audio_qa_gate import evaluate_g3_harmonic_alignment, evaluate_g4_prosody_and_lyrics
from studio_core.export.midi_writer import build_blueprint_midi_bytes, decode_vlq
from studio_core.instrument_catalog import ALL_INSTRUMENTS_FLAT, DRUM_LANES
from studio_core.live_director import apply_director_action
from studio_core.models import MAX_DYNAMIC_TRACKS, SectionSpec, WishBlueprint
from studio_core.pack_loader import PackRegistry, validate_pack
from studio_core.prosody_guard import evaluate_and_align_section
from studio_core.wish_composer import (
    apply_local_rewish, compose_wish_blueprint, musepattern_to_notes, notes_to_musepattern,
    reroll_single_track,
)
from studio_core.wish_inputs import orchestrate_wish


class TestV25Composition(unittest.TestCase):
    def test_pack_catalogue_cli_and_validation_failures(self):
        reg = PackRegistry()
        self.assertEqual(reg.infer_pack_from_wish("Bossa Nova"), "bossa_jazz_cafe")
        self.assertEqual(reg.infer_pack_from_wish("Lo-fi 学习伴奏"), "lofi_tape_study")
        self.assertEqual(reg.infer_pack_from_wish("街机循环", game_loop_mode=True), "chiptune_arcade_loop")
        for row in reg.list_packs():
            self.assertEqual(validate_pack(reg.get_pack(row["id"])), [], row["id"])
        pack = reg.get_pack("acoustic_fingerstyle")
        pack["license"] = "unlicensed"
        pack["instruments"]["drums"] = "unknown"
        pack["drum_patterns"]["Verse"]["kick"].pop()
        pack["progressions"]["A"] = ["X11"]
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "broken.musepack.json"
            bad.write_text(json.dumps(pack), encoding="utf-8")
            capture = io.StringIO()
            with contextlib.redirect_stdout(capture):
                rc = studio_cli.main(["validate-pack", str(bad), "--json"])
            report = json.loads(capture.getvalue())
            self.assertNotEqual(rc, 0)
            self.assertFalse(report["passed"])
            self.assertGreaterEqual(len(report["packs"][0]["errors"]), 4)

    def test_instrument_names_and_overlapping_aliases(self):
        for item in ALL_INSTRUMENTS_FLAT:
            tracks = []
            orchestrate_wish(f"请加入{item['label_en']}伴奏", tracks)
            self.assertEqual([t.instrument for t in tracks], [item["id"]], item["label_en"])
        bp = compose_wish_blueprint("二胡和琵琶，还有古筝、萨克斯、大提琴、手风琴、808，结尾再来一遍二胡",
                                    form_preset="sketch_45s")
        expected = {"erhu_lead", "pipa_jade_pluck", "silk_pluck", "alto_sax_lead",
                    "deep_cello_pulse", "accordion_musette", "glide_808_bass"}
        self.assertEqual(set(bp.provenance["requested_instruments"]), expected)
        for instrument in expected:
            names = [t.name for t in bp.tracks_mix if t.instrument == instrument]
            self.assertEqual(len(names), 1)
            self.assertTrue(any(sec.track_notes.get(names[0]) for sec in bp.sections))
        tracks = []
        orchestrate_wish("、".join(e["id"] for e in ALL_INSTRUMENTS_FLAT), tracks)
        self.assertEqual(len(tracks), MAX_DYNAMIC_TRACKS)
        self.assertEqual(len({t.name for t in tracks}), MAX_DYNAMIC_TRACKS)

    def test_compound_signatures_duration_grid_midi_and_synth(self):
        for meter, stamp in (("3/4", b"\x03\x02\x18\x08"), ("6/8", b"\x06\x03\x24\x08")):
            with self.subTest(meter=meter):
                bp = compose_wish_blueprint("手风琴间奏", form_preset="sketch_45s", time_sig=meter,
                                            target_duration_seconds=45, bpm_override=120)
                self.assertEqual(bp.duration_seconds(), 45)
                self.assertEqual(WishBlueprint.from_dict(bp.to_dict()).beats_per_bar(), 3)
                self.assertTrue(evaluate_g3_harmonic_alignment(bp)["passed"])
                bp = reroll_single_track(bp, "drums")
                bp, _ = apply_local_rewish(bp, "chorus_1", "舒缓")
                bp, _ = apply_director_action(bp, {"action": "add_section", "kind": "Interlude", "bars": 2})
                for sec in bp.sections:
                    for grid in (sec.drum_grid, sec.drum_fill_grid):
                        self.assertEqual(set(grid), set(DRUM_LANES))
                        self.assertTrue(all(len(row) == 12 for row in grid.values()))
                    self.assertEqual([ch["beat"] for ch in sec.chords], list(range(0, sec.bars * 3, 3)))
                    for notes in (sec.melody_notes, sec.arp_notes, sec.bass_notes, *sec.track_notes.values()):
                        self.assertTrue(all(0 <= n["beat"] < sec.bars * 3 for n in notes))
                raw = build_blueprint_midi_bytes(bp, ticks_per_beat=480)
                self.assertIn(b"\xff\x58\x04" + stamp, raw)
                # Inspect conductor events to confirm following sections begin at the correct tick.
                cursor, tick, markers = 22, 0, []
                while len(markers) < 2:
                    delta, cursor = decode_vlq(raw, cursor)
                    tick += delta
                    self.assertEqual(raw[cursor], 255)
                    kind = raw[cursor + 1]
                    length, cursor = decode_vlq(raw, cursor + 2)
                    cursor += length
                    if kind == 6:
                        markers.append(tick)
                self.assertEqual(markers, [0, bp.sections[0].bars * 3 * 480])
                bp.sections = bp.sections[-1:]
                audio = render_blueprint_stems_and_master(bp, sample_rate=8000)
                self.assertEqual(len(audio["master"]), round((bp.duration_seconds() + 0.35) * 8000))
                sec = bp.sections[0]
                self.assertEqual(audio["kick_count"], sum(sec.drum_grid["kick"]) + sum(sec.drum_fill_grid["kick"]))

    def test_musepattern_chords_rests_and_bass(self):
        notes = musepattern_to_notes("[1--,3--,5--] 0_ 4-_ 3- | 1-", time_sig="6/8")
        self.assertEqual([note["pitch"] for note in notes[:3]], [36, 40, 43])
        self.assertEqual([note["beat"] for note in notes], [0, 0, 0, 1.5, 2, 3])
        pattern = notes_to_musepattern(notes, bars=2, time_sig="6/8")
        self.assertEqual(musepattern_to_notes(pattern, time_sig="6/8"), notes)

    def test_compound_accent_and_draft_with_real_melody(self):
        sec = SectionSpec(id="v1", kind="Verse", label="V", bars=1, lyrics_lines=["rain"],
                          melody_notes=[dict(beat=1.5, pitch=60, duration=0.25)])
        self.assertEqual(evaluate_and_align_section(sec, "en", time_sig="6/8")["conflict_count"], 0)
        self.assertEqual(evaluate_and_align_section(sec, "en", time_sig="3/4")["conflict_count"], 1)
        for lang, lines in (("zh", ["茶杯还在窗台", "瓷勺敲了两下"]),
                            ("ja", ["きっぷをなくした", "そっとまどをあけて"]),
                            ("en", ["Hold the door", "Leave the cup for me"])):
            draft = f"[主歌]\n{lines[0]}\n[Chorus]\n{lines[1]}"
            bp = compose_wish_blueprint("纸杯", time_sig="6/8", form_preset="sketch_45s",
                                        language_mode=lang, lyrics_draft=draft)
            self.assertEqual([s.lyrics_lines for s in bp.sections], [[], lines[:1], lines[1:], []])
            for sec in bp.sections[1:3]:
                self.assertEqual(len(sec.lyric_tokens), len(sec.melody_notes))
                self.assertEqual([t.beat_start for t in sec.lyric_tokens], [n["beat"] for n in sec.melody_notes])
            report = evaluate_g4_prosody_and_lyrics(bp)
            self.assertTrue(report["passed"], report)
            self.assertTrue(report["breath_ok"])

    def test_wish_api_variants_and_invalid_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            with TestClient(create_app(projects_dir=Path(tmp) / "projects")) as client:
                body = dict(wish_text="一首波萨诺瓦", time_sig="3/4", lyrics_draft="门边一把旧伞\n今天忘了带走",
                            form_preset="sketch_45s", generate_variants=True)
                reply = client.post("/api/wish", json=body)
                self.assertEqual(reply.status_code, 200, reply.text[:300])
                variants = reply.json()["project"]["variants"]
                self.assertEqual(set(variants), {"A", "B", "C"})
                for bp in variants.values():
                    self.assertEqual(bp["time_sig"], "3/4")
                    self.assertEqual([ln for sec in bp["sections"] for ln in sec["lyrics_lines"]],
                                     body["lyrics_draft"].splitlines())
                for patch in ({"time_sig": "7/8"}, {"lyrics_draft": "[bridge_9]\n请听"}):
                    self.assertEqual(client.post("/api/wish", json={**body, **patch}).status_code, 422)
