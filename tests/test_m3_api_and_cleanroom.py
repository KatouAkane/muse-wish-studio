"""M3 Integration Tests: FastAPI Workbench API, ProjectStore, CLI, Batch Scripts & Full-Repo MIT Clean-Room Audit."""

from __future__ import annotations

import ast
import contextlib
import io
import json
import os
import re
import subprocess
import tempfile
import unittest
from tests.parallel_suite import load_tests
import zipfile
from pathlib import Path

import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

import studio_cli
from backend.app import create_app
from backend.project_store import ProjectStore
from studio_core.export import build_blueprint_midi_bytes
from studio_core.models import StyleDNA
from studio_core.wish_composer import compose_wish_blueprint

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent


def _build_pitched_hum_wav_bytes(sample_rate: int = 22050) -> bytes:
    """Synthesizes a clean multi-note hummed melody (C4 -> D4 -> E4 -> G4 -> E4 -> C4) into WAV bytes."""
    notes_hz = [261.63, 293.66, 329.63, 392.00, 329.63, 261.63]
    seg_sec = 0.42
    n_seg = int(sample_rate * seg_sec)
    t = np.arange(n_seg, dtype=np.float64) / sample_rate
    env = np.minimum(1.0, t / 0.03) * np.minimum(1.0, (seg_sec - t) / 0.04)
    chunks = [
        (0.55 * np.sin(2.0 * np.pi * f0 * t) + 0.22 * np.sin(4.0 * np.pi * f0 * t)) * env
        for f0 in notes_hz
    ]
    mono = np.concatenate(chunks).astype(np.float32)
    buf = io.BytesIO()
    sf.write(buf, mono, sample_rate, format="WAV", subtype="PCM_16")
    return buf.getvalue()


class TestProjectStore(unittest.TestCase):
    def test_crud_and_path_traversal_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ProjectStore(tmp)
            bp = compose_wish_blueprint("夏夜海风电车 City Pop", language_mode="zh")
            proj = store.create_project(bp, variants={"A": bp})
            self.assertTrue(store.exists(proj.project_id))

            loaded = store.load_project(proj.project_id)
            self.assertEqual(loaded.project_id, proj.project_id)
            self.assertEqual(loaded.blueprint.title, bp.title)

            items = store.list_projects()
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["project_id"], proj.project_id)

            # Path traversal rejection
            for bad_id in ("../escape", "a/b", "_personas", "..\\evil", ""):
                with self.assertRaises(ValueError):
                    store.validate_project_id(bad_id)
            with self.assertRaises(ValueError):
                store.resolve_artifact_path(proj.project_id, "../../etc/passwd")

            self.assertTrue(store.delete_project(proj.project_id))
            self.assertFalse(store.exists(proj.project_id))

    def test_style_persona_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ProjectStore(tmp)
            dna = StyleDNA(id="dna_unit_01", name="测试夜风人格", bpm=112, key_root="G", scale_mode="major")
            saved = store.save_persona(dna)
            self.assertTrue(saved.is_file())
            self.assertEqual(len(store.list_personas()), 1)
            fetched = store.get_persona("dna_unit_01")
            self.assertIsNotNone(fetched)
            self.assertEqual(fetched.name, "测试夜风人格")


class TestM3FastAPIRoutes(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.projects_dir = Path(self._tmp.name) / "projects"
        # Use an unreachable loopback port so Core 2 probes degrade instantly and deterministically
        self.app = create_app(
            workspace_root=WORKSPACE_ROOT,
            projects_dir=self.projects_dir,
            packs_dir=WORKSPACE_ROOT / "packs",
            local_gpu_url="http://127.0.0.1:19999",
        )
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.client.close()
        self._tmp.cleanup()

    def test_health_packs_and_engines_status(self) -> None:
        r_health = self.client.get("/api/health")
        self.assertEqual(r_health.status_code, 200)
        hdata = r_health.json()
        self.assertEqual(hdata["status"], "ok")
        self.assertEqual(hdata["license"], "PolyForm-Noncommercial-1.0.0")
        self.assertEqual(hdata["packs_count"], 12)

        r_packs = self.client.get("/api/packs")
        self.assertEqual(r_packs.status_code, 200)
        self.assertEqual(len(r_packs.json()["packs"]), 12)

        r_pack = self.client.get("/api/packs/citypop_1984")
        self.assertEqual(r_pack.status_code, 200)
        self.assertEqual(r_pack.json()["pack"]["license"], "MIT")

        r_missing_pack = self.client.get("/api/packs/nonexistent_pack")
        self.assertEqual(r_missing_pack.status_code, 404)

        r_eng = self.client.get("/api/engines/status")
        self.assertEqual(r_eng.status_code, 200)
        edata = r_eng.json()
        self.assertTrue(edata["core1_whitebox_ready"])
        self.assertIn("symbolic_whitebox", edata["engines"])
        self.assertIn("ace_step_1_5", edata["engines"])
        self.assertIn("openvoice_v2", edata["engines"])
        self.assertIn("cosyvoice_2", edata["engines"])
        self.assertNotIn("diffrhythm_2", edata["engines"])
        self.assertIn("model_routing", edata)
        self.assertIn("pool_health", edata["model_routing"])

    def test_wish_crud_variants_and_blueprint_update(self) -> None:
        r_wish = self.client.post(
            "/api/wish",
            json={
                "wish_text": "夏夜末班电车昭和 City Pop，便利店灯箱嗡鸣",
                "language_mode": "zh",
                "vocal_gender": "female",
                "mood_x": 0.68,
                "mood_y": 0.62,
                "generate_variants": True,
            },
        )
        self.assertEqual(r_wish.status_code, 200)
        body = r_wish.json()
        pid = body["project_id"]
        self.assertEqual(set(body["project"]["variants"].keys()), {"A", "B", "C"})
        self.assertTrue(body["lyric_lint"]["passed"])

        # List & get
        r_list = self.client.get("/api/projects")
        self.assertEqual(r_list.status_code, 200)
        self.assertEqual(len(r_list.json()["projects"]), 1)

        r_get = self.client.get(f"/api/projects/{pid}")
        self.assertEqual(r_get.status_code, 200)
        self.assertEqual(r_get.json()["project"]["project_id"], pid)

        # Switch variant to B and tweak BPM
        r_upd = self.client.put(
            f"/api/projects/{pid}/blueprint",
            json={"active_variant": "B", "bpm": 116},
        )
        self.assertEqual(r_upd.status_code, 200)
        self.assertEqual(r_upd.json()["project"]["active_variant"], "B")
        self.assertEqual(r_upd.json()["project"]["blueprint"]["bpm"], 116)

        # Delete
        r_del = self.client.delete(f"/api/projects/{pid}")
        self.assertEqual(r_del.status_code, 200)
        self.assertTrue(r_del.json()["deleted"])
        self.assertEqual(self.client.get(f"/api/projects/{pid}").status_code, 404)

    def test_local_rewish_and_lock_protection(self) -> None:
        r_wish = self.client.post(
            "/api/wish",
            json={"wish_text": "放学跑向天台的夏空疾走 J-Rock", "language_mode": "ja"},
        )
        self.assertEqual(r_wish.status_code, 200)
        proj = r_wish.json()["project"]
        pid = proj["project_id"]
        sections = proj["blueprint"]["sections"]
        verse_before = next(s for s in sections if s["id"] == "verse_1")
        chorus_before = next(s for s in sections if s["id"] == "chorus_1")

        # Re-wish chorus only -> verse must remain untouched
        r_rw = self.client.post(
            f"/api/projects/{pid}/rewish",
            json={
                "target_section_id": "chorus_1",
                "rewish_instruction": "副歌更燃更爆发并加入爵士色彩和弦",
                "energy_delta": 0.18,
            },
        )
        self.assertEqual(r_rw.status_code, 200)
        rw_data = r_rw.json()
        self.assertTrue(rw_data["rewish_report"]["modified"])
        updated_secs = rw_data["project"]["blueprint"]["sections"]
        verse_after = next(s for s in updated_secs if s["id"] == "verse_1")
        chorus_after = next(s for s in updated_secs if s["id"] == "chorus_1")
        self.assertEqual(verse_before, verse_after)
        self.assertGreaterEqual(chorus_after["energy"], chorus_before["energy"])

        # Lock chorus_1 and attempt rewish -> must refuse modification
        for sec in updated_secs:
            if sec["id"] == "chorus_1":
                sec["locked"] = True
        self.client.put(f"/api/projects/{pid}/blueprint", json={"sections": updated_secs})

        r_locked = self.client.post(
            f"/api/projects/{pid}/rewish",
            json={"target_section_id": "chorus_1", "rewish_instruction": "变得非常安静"},
        )
        self.assertEqual(r_locked.status_code, 200)
        self.assertFalse(r_locked.json()["rewish_report"]["modified"])

    def test_reroll_track_prosody_fix_and_pattern_sync(self) -> None:
        r_wish = self.client.post(
            "/api/wish",
            json={"wish_text": "烟雨江南竹帘茶香五声 R&B", "language_mode": "zh"},
        )
        pid = r_wish.json()["project_id"]
        bp_before = r_wish.json()["project"]["blueprint"]
        chorus_before = next(s for s in bp_before["sections"] if s["id"] == "chorus_1")

        # Reroll drums only -> bass and melody stay untouched
        r_reroll = self.client.post(
            f"/api/projects/{pid}/reroll-track",
            json={"track_name": "drums", "section_id": "chorus_1", "seed_salt": "salt_42"},
        )
        self.assertEqual(r_reroll.status_code, 200)
        chorus_after = next(
            s for s in r_reroll.json()["project"]["blueprint"]["sections"] if s["id"] == "chorus_1"
        )
        self.assertEqual(chorus_before["bass_notes"], chorus_after["bass_notes"])
        self.assertEqual(chorus_before["melody_notes"], chorus_after["melody_notes"])

        # Prosody fix with injected banned AI cliché -> linter must flag P0
        r_pros_bad = self.client.post(
            f"/api/projects/{pid}/prosody-fix",
            json={
                "section_id": "verse_1",
                "lyrics_lines": ["霓虹闪烁照亮命运的齿轮"],
                "apply_fix": True,
            },
        )
        self.assertEqual(r_pros_bad.status_code, 200)
        self.assertFalse(r_pros_bad.json()["lyric_lint"]["passed"])
        self.assertGreaterEqual(r_pros_bad.json()["lyric_lint"]["p0_count"], 2)

        # Prosody fix with clean concrete imagery -> passes linter & aligns tokens
        r_pros_ok = self.client.post(
            f"/api/projects/{pid}/prosody-fix",
            json={
                "section_id": "verse_1",
                "lyrics_lines": ["便利店收据折进外套口袋", "半罐温汽水摆在窗台边"],
                "apply_fix": True,
            },
        )
        self.assertEqual(r_pros_ok.status_code, 200)
        self.assertTrue(r_pros_ok.json()["lyric_lint"]["passed"])
        self.assertIn("verse_1", r_pros_ok.json()["section_reports"])

        # MusePattern DSL bidirectional sync
        r_dsl = self.client.post(
            f"/api/projects/{pid}/pattern-sync",
            json={
                "section_id": "verse_1",
                "direction": "dsl_to_notes",
                "pattern_dsl": "1 2 3 5_ 6_ | 5 - 3 2",
            },
        )
        self.assertEqual(r_dsl.status_code, 200)
        self.assertGreaterEqual(len(r_dsl.json()["melody_notes"]), 7)

    def test_hum_to_song_and_style_learn_pipeline(self) -> None:
        hum_bytes = _build_pitched_hum_wav_bytes()
        r_hum = self.client.post(
            "/api/hum-to-song",
            files={"file": ("my_hum.wav", hum_bytes, "audio/wav")},
            data={"wish_text": "温暖木吉他民谣编曲", "language_mode": "zh"},
        )
        self.assertEqual(r_hum.status_code, 200)
        hbody = r_hum.json()
        self.assertGreater(hbody["motif"]["note_count"], 0)
        self.assertIn("hum_source", hbody["project"]["artifacts"])

        # Learn style from WAV + MIDI simultaneously (multi-track persona aggregation)
        ref_bp = compose_wish_blueprint("午夜高架合成波", genre_pack_id="cyber_synthwave_drive", language_mode="en")
        midi_bytes = build_blueprint_midi_bytes(ref_bp)
        r_learn = self.client.post(
            "/api/style/learn",
            files=[
                ("files", ("ref_a.wav", hum_bytes, "audio/wav")),
                ("files", ("ref_b.mid", midi_bytes, "audio/midi")),
            ],
            data={"persona_name": "夜航双轨人格"},
        )
        self.assertEqual(r_learn.status_code, 200)
        lbody = r_learn.json()
        self.assertEqual(lbody["source_count"], 2)
        dna_id = lbody["style_dna"]["id"]
        self.assertEqual(lbody["style_dna"]["source_type"], "multi_track_persona")
        self.assertIn("编曲拉片解析报告", lbody["style_dna"]["pull_sheet_markdown"])

        r_personas = self.client.get("/api/style/personas")
        self.assertEqual(r_personas.status_code, 200)
        self.assertTrue(any(p["id"] == dna_id for p in r_personas.json()["personas"]))

        # Use learned StyleDNA in /api/wish and verify originality guard runs
        r_styled_wish = self.client.post(
            "/api/wish",
            json={
                "wish_text": "带着复古合成器律动的英文夜行歌",
                "language_mode": "en",
                "style_dna_id": dna_id,
                "generate_variants": False,
            },
        )
        self.assertEqual(r_styled_wish.status_code, 200)
        self.assertEqual(r_styled_wish.json()["project"]["blueprint"]["style_dna_id"], dna_id)
        self.assertIsNotNone(r_styled_wish.json()["originality_check"])

    def test_plus_coproducer_bridge_export_and_import(self) -> None:
        r_wish = self.client.post(
            "/api/wish",
            json={"wish_text": "Late night convenience store drive in English R&B", "language_mode": "en"},
        )
        pid = r_wish.json()["project_id"]

        # Export work order
        r_exp = self.client.post(
            f"/api/projects/{pid}/plus-bridge",
            json={
                "action": "export",
                "target_section_id": "chorus_1",
                "task_mode": "english_idiomatic_lyrics_and_jazz_voicing",
            },
        )
        self.assertEqual(r_exp.status_code, 200)
        wo = r_exp.json()["work_order"]
        self.assertIn("patch_schema", wo["prompt_to_copy"])
        self.assertEqual(wo["section_ids"], ["chorus_1"])

        # Import JSON patch
        patch = {
            "sections": [
                {
                    "section_id": "chorus_1",
                    "chord_symbols": ["Fmaj9", "E7alt", "Am9", "Dm9"],
                    "lyrics_lines": [
                        "Paper cup still warm on the dashboard tray",
                        "Green light blinks while we drift away",
                    ],
                }
            ]
        }
        r_imp = self.client.post(
            f"/api/projects/{pid}/plus-bridge",
            json={"action": "import", "patch_payload": json.dumps(patch)},
        )
        self.assertEqual(r_imp.status_code, 200)
        imp = r_imp.json()
        self.assertEqual(imp["updated_section_ids"], ["chorus_1"])
        self.assertTrue(imp["lyric_lint"]["passed"])
        chorus = next(s for s in imp["project"]["blueprint"]["sections"] if s["id"] == "chorus_1")
        self.assertEqual(chorus["chords"][0]["symbol"], "Fmaj9")
        self.assertTrue(len(chorus["chords"][0]["midi_voicing"]) >= 3)

    def test_render_export_and_secure_file_serving(self) -> None:
        r_wish = self.client.post(
            "/api/wish",
            json={
                "form_preset": "sketch_45s",
                "wish_text": "奇幻古迹探索与战斗循环配乐",
                "game_loop_mode": True,
                "generate_variants": False,
            },
        )
        pid = r_wish.json()["project_id"]

        # Request Core 2 (`ace_step_1_5`) while local GPU worker is offline -> graceful fallback to Core 1 white-box
        r_render = self.client.post(
            f"/api/projects/{pid}/render",
            json={
                "engine_mode": "ace_step_1_5",
                "sample_rate": 22050,
                "fallback_to_whitebox": True,
                "run_qa": True,
            },
        )
        self.assertEqual(r_render.status_code, 200)
        rdata = r_render.json()
        self.assertTrue(rdata["render_result"]["degraded_to_whitebox"])
        self.assertTrue(rdata["qa_report"]["passed"])
        self.assertIn("master_wav", rdata["artifact_urls"])
        self.assertIn("game_layer_calm", rdata["artifact_urls"])

        # Export full commercial bundle
        r_export = self.client.post(
            f"/api/projects/{pid}/export",
            json={"create_zip": True, "sample_rate": 22050},
        )
        self.assertEqual(r_export.status_code, 200)
        edata = r_export.json()
        self.assertIn("midi", edata["download_urls"])
        self.assertIn("lead_sheet_html", edata["download_urls"])
        self.assertIn("lyric_card_html", edata["download_urls"])
        self.assertIn("bundle_zip", edata["download_urls"])

        # Fetch rendered files through /api/projects/{id}/files/...
        r_wav = self.client.get(rdata["artifact_urls"]["master_wav"])
        self.assertEqual(r_wav.status_code, 200)
        self.assertTrue(r_wav.content.startswith(b"RIFF"))

        r_mid = self.client.get(edata["download_urls"]["midi"])
        self.assertEqual(r_mid.status_code, 200)
        self.assertTrue(r_mid.content.startswith(b"MThd"))

        r_zip = self.client.get(edata["download_urls"]["bundle_zip"])
        self.assertEqual(r_zip.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(r_zip.content), "r") as zf:
            names = set(zf.namelist())
            self.assertIn("master.wav", names)
            self.assertIn("song.mid", names)
            self.assertIn("lead_sheet.html", names)
            self.assertIn("lyric_card.html", names)

        # Path traversal via file route must be blocked
        r_bad = self.client.get(f"/api/projects/{pid}/files/../../LICENSE")
        self.assertIn(r_bad.status_code, (400, 404))


class TestStudioCLIAndBatchScripts(unittest.TestCase):
    def _run_cli(self, argv: list[str]) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = studio_cli.main(argv)
        return rc, buf.getvalue()

    def test_cli_full_workflow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdir = str(Path(tmp) / "cli_projects")

            # 1. wish (with --projects-dir BEFORE subcommand to verify argparse inheritance)
            rc, out = self._run_cli(
                [
                    "--projects-dir",
                    pdir,
                    "--json",
                    "wish",
                    "夏夜便利店海风 City Pop",
                    "--form",
                    "sketch_45s",
                    "--lang",
                    "zh",
                    "--no-variants",
                ]
            )
            self.assertEqual(rc, 0)
            wdata = json.loads(out)
            pid = wdata["project_id"]
            self.assertEqual(wdata["genre_pack_id"], "citypop_1984")

            # 2. rewish
            rc, out = self._run_cli(
                [
                    "rewish",
                    pid,
                    "--projects-dir",
                    pdir,
                    "--section",
                    "chorus_1",
                    "--instruction",
                    "副歌更燃",
                    "--json",
                ]
            )
            self.assertEqual(rc, 0)
            self.assertTrue(json.loads(out)["rewish_report"]["modified"])

            # 3. reroll-track
            rc, out = self._run_cli(
                [
                    "reroll-track",
                    pid,
                    "--projects-dir",
                    pdir,
                    "--track",
                    "bass",
                    "--salt",
                    "cli_salt_1",
                    "--json",
                ]
            )
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(out)["rerolled_track"], "bass")

            # 4. qa (auto-renders at 22050 Hz and runs 4-Gate audit)
            rc, out = self._run_cli(
                [
                    "qa",
                    pid,
                    "--projects-dir",
                    pdir,
                    "--sample-rate",
                    "22050",
                    "--json",
                ]
            )
            self.assertEqual(rc, 0)
            qdata = json.loads(out)
            self.assertTrue(qdata["qa_report"]["passed"])

            # 5. learn-style on generated committed master.wav
            pjson = json.loads((Path(pdir) / pid / "project.json").read_text(encoding="utf-8"))
            wav_path = Path(pdir) / pid / pjson["artifacts"]["master_wav"]
            self.assertTrue(wav_path.is_file())
            rc, out = self._run_cli(
                [
                    "learn-style",
                    str(wav_path),
                    "--projects-dir",
                    pdir,
                    "--name",
                    "CLI测试风格",
                    "--json",
                ]
            )
            self.assertEqual(rc, 0)
            ldata = json.loads(out)
            self.assertEqual(ldata["style_dna"]["name"], "CLI测试风格")

            # 6. engines & projects listing
            rc, out = self._run_cli(["engines", "--json"])
            self.assertEqual(rc, 0)
            self.assertTrue(json.loads(out)["core1_whitebox_ready"])

            rc, out = self._run_cli(["projects", "--projects-dir", pdir, "--json"])
            self.assertEqual(rc, 0)
            self.assertEqual(len(json.loads(out)["projects"]), 1)

    def test_windows_batch_scripts_and_dry_run(self) -> None:
        start_bat = WORKSPACE_ROOT / "scripts" / "start_studio.bat"
        gpu_bat = WORKSPACE_ROOT / "scripts" / "setup_phase2_gpu.bat"
        self.assertTrue(start_bat.is_file())
        self.assertTrue(gpu_bat.is_file())

        start_txt = start_bat.read_text(encoding="utf-8")
        gpu_txt = gpu_bat.read_text(encoding="utf-8")

        self.assertIn("studio_cli.py", start_txt)
        self.assertIn("8765", start_txt)
        self.assertIn("127.0.0.1", start_txt)

        for green_tool in (".venv-gpu", "ACE-Step", "OpenVoice", "CosyVoice", "demucs", "basic-pitch"):
            self.assertIn(green_tool, gpu_txt)
        self.assertNotIn("DiffRhythm", gpu_txt)

        if os.name == "nt":
            proc_start = subprocess.run(
                ["cmd", "/c", str(start_bat), "--check"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
                check=False,
            )
            self.assertEqual(proc_start.returncode, 0, msg=proc_start.stdout + proc_start.stderr)
            self.assertIn("Check mode passed", proc_start.stdout)

            proc = subprocess.run(
                ["cmd", "/c", str(gpu_bat), "--check"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            self.assertIn("Dry-run mode enabled", proc.stdout)


class TestFullRepoCommercialCleanRoom(unittest.TestCase):
    """Enforces AGENTS.md Commercial Clean-Room Law across the entire repository."""

    RED_LIST_IMPORT_ROOTS = {
        "pedalboard",
        "seed_vc",
        "seedvc",
        "strudel",
        "audiocraft",
        "musicgen",
        "diffsinger",
    }

    RED_LIST_SCRIPT_PATTERNS = [
        re.compile(r"\bpedalboard\b", re.IGNORECASE),
        re.compile(r"\bseed[-_]?vc\b", re.IGNORECASE),
        re.compile(r"\bstrudel\b", re.IGNORECASE),
        re.compile(r"\baudiocraft\b", re.IGNORECASE),
        re.compile(r"\bmusicgen\b", re.IGNORECASE),
        re.compile(r"\bdiffsinger\b", re.IGNORECASE),
    ]

    INFECTIOUS_LICENSE_RE = re.compile(
        r"(?<!zero\s)(?<!no\s)(?<!non-)\b(AGPL|GPL-?2|GPL-?3|LGPL|CC-BY-NC)\b",
        re.IGNORECASE,
    )

    TODO_RE = re.compile(r"\b(TODO|FIXME|XXX)\b")

    def _iter_production_python_files(self) -> list[Path]:
        files: list[Path] = []
        for sub in ("studio_core", "backend"):
            root = WORKSPACE_ROOT / sub
            if root.is_dir():
                files.extend(sorted(root.rglob("*.py")))
        cli_file = WORKSPACE_ROOT / "studio_cli.py"
        if cli_file.is_file():
            files.append(cli_file)
        return files

    def test_mit_license_packs_and_no_custom_agents(self) -> None:
        lic = WORKSPACE_ROOT / "LICENSE"
        self.assertTrue(lic.is_file())
        self.assertIn("PolyForm Noncommercial License 1.0.0", lic.read_text(encoding="utf-8"))

        # AGENTS.md Rule 1.1: no custom resident `.agents/agents/`
        self.assertFalse((WORKSPACE_ROOT / ".agents" / "agents").exists())

        packs_dir = WORKSPACE_ROOT / "packs"
        pack_files = sorted(packs_dir.glob("*.musepack.json"))
        self.assertGreaterEqual(len(pack_files), 12)
        for pf in pack_files:
            data = json.loads(pf.read_text(encoding="utf-8"))
            self.assertEqual(data.get("license"), "MIT", msg=f"Pack {pf.name} must declare MIT license.")

    def test_zero_red_listed_imports_and_infectious_licenses(self) -> None:
        # 1. AST-level import check + executable code check on all production Python files
        for py_file in self._iter_production_python_files():
            src = py_file.read_text(encoding="utf-8")
            tree = ast.parse(src, filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        root_mod = alias.name.split(".")[0].lower()
                        self.assertNotIn(
                            root_mod,
                            self.RED_LIST_IMPORT_ROOTS,
                            msg=f"Red-listed import '{alias.name}' found in {py_file}",
                        )
                elif isinstance(node, ast.ImportFrom) and node.module:
                    root_mod = node.module.split(".")[0].lower()
                    self.assertNotIn(
                        root_mod,
                        self.RED_LIST_IMPORT_ROOTS,
                        msg=f"Red-listed import from '{node.module}' found in {py_file}",
                    )

            # Check no infectious license headers or pip strings
            for line_no, line in enumerate(src.splitlines(), start=1):
                if self.INFECTIOUS_LICENSE_RE.search(line):
                    self.fail(f"Infectious license reference at {py_file}:{line_no}: {line.strip()}")

        # 2. Scan scripts/, packs/, and frontend/ (when present) for red-listed packages or infectious licenses
        for folder in ("scripts", "packs", "frontend"):
            fdir = WORKSPACE_ROOT / folder
            if not fdir.is_dir():
                continue
            for fp in sorted(fdir.rglob("*")):
                if not fp.is_file():
                    continue
                txt = fp.read_text(encoding="utf-8", errors="ignore")
                for pat in self.RED_LIST_SCRIPT_PATTERNS:
                    m = pat.search(txt)
                    self.assertIsNone(m, msg=f"Red-listed package '{m.group(0) if m else ''}' found in {fp}")
                m_lic = self.INFECTIOUS_LICENSE_RE.search(txt)
                self.assertIsNone(m_lic, msg=f"Infectious license token found in {fp}: {m_lic.group(0) if m_lic else ''}")

    def test_zero_todo_or_placeholder_stubs(self) -> None:
        for py_file in self._iter_production_python_files():
            src = py_file.read_text(encoding="utf-8")
            self.assertIsNone(
                self.TODO_RE.search(src),
                msg=f"TODO/FIXME/XXX placeholder found in production file {py_file}",
            )
            tree = ast.parse(src, filename=str(py_file))
            # Allow `raise NotImplementedError` ONLY inside `@abstractmethod` definitions
            abstract_func_nodes: set[int] = set()
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    for dec in node.decorator_list:
                        if (isinstance(dec, ast.Name) and dec.id == "abstractmethod") or (
                            isinstance(dec, ast.Attribute) and dec.attr == "abstractmethod"
                        ):
                            for sub in ast.walk(node):
                                abstract_func_nodes.add(id(sub))
            for node in ast.walk(tree):
                if isinstance(node, ast.Raise) and id(node) not in abstract_func_nodes:
                    exc = node.exc
                    is_nie = (isinstance(exc, ast.Name) and exc.id == "NotImplementedError") or (
                        isinstance(exc, ast.Call)
                        and isinstance(exc.func, ast.Name)
                        and exc.func.id == "NotImplementedError"
                    )
                    self.assertFalse(is_nie, msg=f"Non-abstract NotImplementedError stub found in {py_file}")


if __name__ == "__main__":
    unittest.main()
