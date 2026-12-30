"""Verify the G1 workbench contract through the real refactored FastAPI mount."""

from __future__ import annotations

import asyncio
import inspect
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi import routing as fastapi_routing
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from starlette.routing import Mount

from backend.app import BudgetedUploadRoute, create_app


# Order matters: stacked decorators apply inside out; Phase D precedes files;
# budgeted uploads precede the static mount or fallback root. G1 273b6ec plus the G6 local audition and pocket routes.
EXPECTED_ROUTES = """GET /api/prosody/rhymes 200 rhymes sync
GET /api/chords/colors 200 chord_palette sync
GET /api/samples/packs 200 sample_packs sync
GET /api/samples/preview 200 sample_preview sync
GET /api/engines/loras 200 lora_packs sync
GET /api/samples/manifest 200 samples_manifest sync
GET /api/samples/{pack}/{file} 200 sample_block sync
GET /api/health 200 get_health sync
GET /api/packs 200 list_packs sync
GET /api/instruments 200 list_instruments sync
GET /api/packs/{pack_id} 200 get_pack_detail sync
GET /api/engines/providers 200 settings sync
POST /api/engines/providers 200 save_providers async
POST /api/engines/providers/{operation} 200 provider_action sync
GET /api/engines/models 200 model_download_status sync
POST /api/engines/models/{key}/{action} 202 model_download_action async
POST /api/lead-sheet/{mode} 200 preview_sheet sync
GET /api/engines/status 200 get_engines_status sync
POST /api/engines/free-vram 200 free_engines_vram sync
POST /api/engines/idle-policy 200 update_engines_idle_policy sync
GET /api/samples/user-region 200 sample_user_region sync
GET /api/ui-focus 200 get_ui_focus_state sync
POST /api/ui-focus 200 report_ui_focus_state sync
GET /api/live-events/poll 200 poll_live_events sync
GET /api/live-events 200 stream_live_events async
GET /api/projects 200 list_projects sync
GET /api/projects/{project_id} 200 get_project sync
DELETE /api/projects/{project_id} 200 delete_project sync
PATCH /api/projects/{project_id} 200 update_project_blueprint sync
PUT /api/projects/{project_id}/blueprint 200 update_project_blueprint sync
PATCH /api/projects/{project_id}/blueprint 200 update_project_blueprint sync
PATCH /api/projects/{project_id}/meta 200 update_meta sync
POST /api/projects/{project_id}/duplicate 200 duplicate_project sync
PATCH /api/projects/{project_id}/tracks/{track_name} 200 patch_track sync
PATCH /api/projects/{project_id}/sections/{sec_id} 200 patch_section sync
POST /api/wish 200 create_wish_project sync
POST /api/director 200 execute_director_command sync
POST /api/projects/{project_id}/undo 200 undo_last_copilot_edit sync
POST /api/projects/{project_id}/redo 200 redo_last_edit sync
POST /api/projects/{project_id}/rewish 200 rewish_section sync
POST /api/projects/{project_id}/reroll-track 200 reroll_track sync
POST /api/projects/{project_id}/prosody-fix 200 prosody_fix sync
POST /api/projects/{project_id}/pattern-sync 200 sync_musepattern sync
GET /api/style/personas 200 list_personas sync
GET /api/style/personas/{dna_id} 200 get_persona sync
POST /api/projects/{project_id}/plus-bridge 200 plus_coproducer_bridge sync
POST /api/projects/{project_id}/jobs/render 202 queue_render sync
POST /api/projects/{project_id}/jobs/export 202 queue_export sync
GET /api/jobs/{job_id} 200 get_job sync
GET /api/jobs/{job_id}/events 200 job_events async
POST /api/jobs/{job_id}/cancel 200 cancel_job sync
POST /api/projects/{project_id}/render 200 render_project sync
POST /api/projects/{project_id}/export 200 export_project sync
POST /api/projects/{pid}/takes 200 takes async
POST /api/projects/{pid}/takes-preview 200 takes_preview async
GET /api/projects/{pid}/vocal-pitch 200 pitch sync
POST /api/projects/{pid}/vocal-tune 200 tune sync
POST /api/projects/{pid}/vocal-tune-preview 200 vocal_tune_preview async
POST /api/projects/{pid}/wide-vocal-pocket 200 wide_pocket sync
GET /api/projects/{pid}/retained-harmony-context 200 retained_harmony_context sync
POST /api/projects/{pid}/retained-harmony 200 retained_harmony async
POST /api/projects/{pid}/convert-recording 200 convert sync
POST /api/wish/import-character-dna 200 dna async
GET /api/wish/locked-reference/{filename} 200 reference sync
POST /api/projects/{pid}/cover 200 cover async
GET /api/projects/{pid}/mv 200 preview sync
POST /api/projects/{pid}/jobs/mv 202 video sync
POST /api/projects/{pid}/jobs/album 202 album sync
GET /api/albums/{name}/album.zip 200 download sync
GET /api/projects/{project_id}/files/{file_path:path} 200 serve_project_file sync
POST /api/voices 200 extract_voice async
POST /api/hum-to-song 200 hum_to_song async
POST /api/style/learn 200 learn_style_dna async
GET / 200 root_index sync
""".splitlines()
LOCAL_SETTINGS_ROUTES = {
    "GET /api/samples/user-region",
    "POST /api/projects/{pid}/takes",
    "POST /api/projects/{pid}/takes-preview",
    "GET /api/projects/{pid}/vocal-pitch",
    "POST /api/projects/{pid}/vocal-tune",
    "POST /api/projects/{pid}/vocal-tune-preview",
    "POST /api/projects/{pid}/wide-vocal-pocket",
    "GET /api/projects/{pid}/retained-harmony-context",
    "POST /api/projects/{pid}/retained-harmony",
    "POST /api/projects/{pid}/convert-recording",
    "POST /api/wish/import-character-dna",
    "GET /api/wish/locked-reference/{filename}",
    "POST /api/projects/{pid}/cover",
    "GET /api/projects/{pid}/mv",
    "POST /api/projects/{pid}/jobs/mv",
    "POST /api/projects/{pid}/jobs/album",
    "GET /api/albums/{name}/album.zip",
    "GET /api/engines/providers",
    "POST /api/engines/providers",
    "POST /api/engines/providers/{operation}",
    "GET /api/engines/models",
    "POST /api/engines/models/{key}/{action}",
}


class BackendRouteContractTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, {"MUSEWISH_CONTROL_DIR": str(self.root / "control")}))
        self.packs = Path(__file__).resolve().parents[1] / "packs"

    def build_app(self):
        return create_app(workspace_root=self.root, projects_dir=self.root / "projects", packs_dir=self.packs)

    def test_g1_method_order_name_status_and_sync_contract(self):
        app = self.build_app()
        with TestClient(app) as client:
            # FastAPI 0.137+ preserves included routers instead of flattening app.routes.
            # Use its effective view without changing the G1 route fixture or the app.
            expand = getattr(fastapi_routing, "iter_route_contexts", None)
            candidates = expand(app.routes) if callable(expand) else app.routes
            routes = [r for r in candidates if isinstance(getattr(r, "original_route", r), APIRoute)]
            got = [
                f"{method} {route.path} {route.status_code or 200} {route.name} "
                + ("async" if inspect.iscoroutinefunction(route.endpoint) else "sync")
                for route in routes for method in sorted(route.methods)
            ]
            self.assertEqual(got, EXPECTED_ROUTES)
            self.assertEqual(
                [r.path for r in routes if isinstance(getattr(r, "original_route", r), BudgetedUploadRoute)],
                ["/api/voices", "/api/hum-to-song", "/api/style/learn"],
            )
            guards = {
                f"{method} {route.path}": dep.call
                for route in routes for method in route.methods for dep in route.dependant.dependencies
                if getattr(dep.call, "__name__", None) == "local_settings"
            }
            self.assertEqual(set(guards), LOCAL_SETTINGS_ROUTES)
            self.assertEqual(len(set(guards.values())), 1)
            schema = client.get("/openapi.json").json()
            self.assertIn("202", schema["paths"]["/api/projects/{project_id}/jobs/render"]["post"]["responses"])
            self.assertIn("WishRequest", schema["components"]["schemas"])
            self.assertFalse(client.get("/").json()["frontend_mounted"])

    def test_frontend_mount_last_and_health_not_shadowed(self):
        (self.root / "frontend").mkdir()
        (self.root / "frontend" / "index.html").write_text("<title>MuseWish fixture</title>", encoding="utf-8")
        app = self.build_app()
        self.assertIsInstance(app.routes[-1], Mount)
        self.assertEqual(app.routes[-1].name, "frontend")
        with TestClient(app) as client:
            page = client.get("/")
            self.assertEqual(page.status_code, 200)
            self.assertEqual(page.headers["cache-control"], "no-cache")
            self.assertIn("MuseWish fixture", page.text)
            health = client.get("/api/health").json()
            self.assertEqual(health["service"], "musewish-studio-backend")
            self.assertTrue(health["frontend_mounted"])
            self.assertEqual(client.get("/api/projects").json(), {"projects": []})

    def test_repeated_lifespan_routes_use_current_job_queue_and_executor(self):
        app = self.build_app()
        old_jobs = app.state.jobs
        old_executor = app.state.dsp_executor
        with TestClient(app) as client:
            self.assertEqual(client.get("/api/jobs/missing").status_code, 404)
        self.assertTrue(old_jobs.closing)
        with TestClient(app) as client:
            self.assertIsNot(app.state.jobs, old_jobs)
            self.assertIsNot(app.state.dsp_executor, old_executor)
            job = SimpleNamespace(snapshot=lambda: {"state": "fixture"})
            with patch.object(app.state.jobs, "get", return_value=job) as get:
                self.assertEqual(client.get("/api/jobs/fixture").json(), {"state": "fixture"})
                get.assert_called_once_with("fixture")
            with patch.object(app.state.audio_router.gpu_adapter, "extract_voice", return_value={"name": "fixture"}) as voice:
                result = client.post("/api/voices", data={"name": "fixture"}, files={"file": ("voice.wav", b"fixture")})
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.json(), {"name": "fixture"})
                voice.assert_called_once()
            self.assertEqual(app.state.upload_budget.snapshot()["active_jobs"], 0)

    def test_sse_handshake_headers_and_poll_share_live_hub(self):
        app = self.build_app()
        with TestClient(app) as client:
            self.assertEqual(client.post("/api/ui-focus", json={"active_tab": "pianoroll"}).status_code, 200)
            focus = client.get("/api/ui-focus").json()["ui_focus"]
            self.assertEqual(focus["active_tab"], "pianoroll")
            route = next(route for route in app.routes if isinstance(route, APIRoute) and route.path == "/api/live-events")

            async def first_event():
                response = await route.endpoint()
                try:
                    self.assertIn("text/event-stream", response.headers["content-type"])
                    self.assertEqual(response.headers["cache-control"], "no-cache, no-transform")
                    self.assertEqual(response.headers["x-accel-buffering"], "no")
                    chunk = await anext(response.body_iterator)
                    self.assertTrue(chunk.startswith("data: "))
                    return json.loads(chunk.removeprefix("data: "))
                finally:
                    await response.body_iterator.aclose()

            event = asyncio.run(first_event())
            self.assertEqual(event["type"], "connected")
            self.assertEqual(event["ui_focus"], focus)
            self.assertEqual(client.get("/api/live-events/poll").status_code, 200)
