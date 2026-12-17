"""Catalog, local provider settings, health, and live workbench state."""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from studio_core import __version__ as CORE_VERSION
from studio_core.audio import AudioEngineRouter
from studio_core.instrument_catalog import get_instrument_catalog_payload
from studio_core.live_director import LiveCoPilotHub
from studio_core.model_router import MultiModelRouter
from studio_core.model_download import ModelDownload
from studio_core.model_download_transport import MODEL_ID
from studio_core.models import WishBlueprint
from studio_core.pack_loader import PackRegistry
from .project_store import ProjectStore
from ._api_models import GPUIdlePolicyUpdateRequest, UIFocusReportRequest
from ._api_helpers import _history_depths


def register_sample_routes(router: APIRouter, data_root: Path) -> None:
    @router.get("/api/prosody/rhymes")
    def rhymes(word:str,lang:Literal["zh","ja","en"]="zh",prev_pitch:int=0,pitch:int=0,
               next_pitch:int=0,prev_tone:int=0,next_tone:int=0):
        from studio_core.rhyme_lexicon import candidates
        if not 1<=len(word)<=48 or not (0<=prev_tone<=4 and 0<=next_tone<=4):
            raise HTTPException(422,"Invalid word or tone")
        return candidates(word,lang,prev_pitch,pitch,next_pitch,prev_tone,next_tone)

    @router.get("/api/chords/colors")
    def chord_palette(symbol:str,key:str="C",before:str="",after:str=""):
        from studio_core.motif_composer import colors
        return {"colors":colors(symbol,key,before,after)}

    @router.get("/api/samples/packs")
    def sample_packs():
        from studio_core.audio.sample_engine import inventory
        return {"packs":inventory()}

    @router.get("/api/samples/preview")
    def sample_preview(name:str,builtin:bool=True):
        from fastapi import Response
        from studio_core.audio.sample_engine import preview
        try:
            return Response(preview(name,builtin),media_type="audio/wav")
        except ValueError as exc:
            raise HTTPException(404,str(exc)) from exc

    @router.get("/api/engines/loras")
    def lora_packs():
        from studio_core.lora import scan_loras
        try:
            models_root = Path(os.environ.get("MUSEWISH_MODELS_DIR") or (data_root / ".phase2_models"))
            return scan_loras(models_root)
        except (OSError,RuntimeError,ValueError) as exc:
            raise HTTPException(422,"LoRA 目录不安全或不可用") from exc

    @router.get("/api/samples/manifest")
    def samples_manifest():
        from studio_core.audio.sample_engine import manifest
        return JSONResponse(manifest(), headers={"Cache-Control":"public, max-age=300"})

    @router.get("/api/samples/{pack}/{file}")
    def sample_block(pack: str, file: str):
        from fastapi import Response
        from studio_core.audio.sample_engine import BANK, manifest
        from studio_core.safe_fs import safe_read_bytes, sha256_bytes
        entry = next((r for r in manifest()["samples"] if (pack,file)==(r["pack"],r["file"])), None)
        if not entry:
            raise HTTPException(404, "Unknown sample")
        raw = safe_read_bytes(BANK, f"{pack}/{file}", max_bytes=1000000)
        if sha256_bytes(raw) != entry["sha256"]:
            raise HTTPException(409, "Sample integrity error")
        return Response(raw, media_type="audio/wav",
                        headers={"Cache-Control":"public, max-age=86400", "ETag":'"'+entry["sha256"]+'"'})


def register_catalog_routes(
    router: APIRouter, store: ProjectStore, pack_reg: PackRegistry,
    model_router: MultiModelRouter, audio_router: AudioEngineRouter, frontend_dir: Path,
    model_download: ModelDownload,
) -> Callable[[Request], None]:
    # ------------------------------------------------------------------
    # Health, Packs & 3-Core Engine Status
    # ------------------------------------------------------------------

    @router.get("/api/health")
    def get_health() -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "musewish-studio-backend",
            "version": CORE_VERSION,
            "license": "PolyForm-Noncommercial-1.0.0",
            "projects_dir": str(store.projects_dir),
            "packs_count": len(pack_reg.list_packs()),
            "frontend_mounted": frontend_dir.is_dir() and (frontend_dir / "index.html").is_file(),
        }

    @router.get("/api/packs")
    def list_packs() -> dict[str, Any]:
        pack_reg.reload()
        return {"packs": pack_reg.list_packs()}

    @router.get("/api/instruments")
    def list_instruments() -> dict[str, Any]:
        return get_instrument_catalog_payload()

    @router.get("/api/packs/{pack_id}")
    def get_pack_detail(pack_id: str) -> dict[str, Any]:
        packs = {p["id"]: p for p in pack_reg.list_packs()}
        if pack_id not in packs:
            raise HTTPException(status_code=404, detail=f"Pack '{pack_id}' not found.")
        raw = dict(pack_reg.get_pack(pack_id))
        raw.pop("_source_path", None)
        return {"pack": raw}

    from studio_core import providers

    from fastapi import Depends
    def local_settings(request: Request):
        if (request.url.hostname not in ("127.0.0.1","localhost","testserver","::1")
                or request.client.host not in ("127.0.0.1","::1","testclient")
                or request.headers.get("origin",str(request.base_url).rstrip("/")) != str(request.base_url).rstrip("/")):
            raise HTTPException(403,detail="Local settings only")

    @router.get("/api/engines/providers",dependencies=[Depends(local_settings)])
    def settings():
        return providers.provider_status()

    @router.post("/api/engines/providers",dependencies=[Depends(local_settings)])
    async def save_providers(request: Request):
        try:
            data = await request.json()
        except (ValueError, TypeError):
            raise HTTPException(400, detail="无效的配置") from None
        if isinstance(data, dict) and "ffmpeg_wizard" in data:
            # Launching a system process requires a same-origin local browser POST.
            if (request.headers.get("origin") != str(request.base_url).rstrip("/")
                    or request.headers.get("sec-fetch-site") != "same-origin"
                    or request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json"):
                raise HTTPException(403, detail="仅允许本机页面运行 FFmpeg 自检")
            if set(data) != {"ffmpeg_wizard"}:
                raise HTTPException(400, detail="请单独提交 FFmpeg 配置")
            from studio_core.export import ffmpeg_local

            try:
                return await asyncio.to_thread(ffmpeg_local.wizard, data["ffmpeg_wizard"])
            except TimeoutError:
                raise HTTPException(409, detail="正在运行 FFmpeg 自检，请稍后再试") from None
            except (OSError, ValueError):
                raise HTTPException(400, detail="请检查 FFmpeg 本机路径、文件是否已更新和配置目录权限") from None
        try:
            result = await asyncio.to_thread(providers.save_config,data)
            if data.get("tier")==1:
                policy = await asyncio.to_thread(audio_router.set_gpu_idle_policy,180)
                result["idle_policy"] = bool(policy.get("updated"))
            return result
        except Exception:
            raise HTTPException(400,detail="请检查 HTTPS 地址、凭据和配置目录权限") from None

    @router.post("/api/engines/providers/{operation}",dependencies=[Depends(local_settings)])
    def provider_action(operation:str):
        start = time.monotonic()
        try:
            if operation=="llm":
                ok = providers.OpenAICompatLLMProvider().probe()
            elif operation=="shutdown":
                ok = providers.RemoteGPUWorkerAdapter().shutdown()
            elif operation=="gpu":
                ok = providers.RemoteGPUWorkerAdapter().worker_status()["online"]
            else:
                raise ValueError
            return {"ok":ok,"ms":round(1000*(time.monotonic()-start))}
        except Exception:
            raise HTTPException(502,detail="节点未配置、鉴权失败或连接超时") from None

    @router.get("/api/engines/models", dependencies=[Depends(local_settings)])
    def model_download_status():
        return model_download.snapshot()

    @router.post("/api/engines/models/{key}/{action}", status_code=202, dependencies=[Depends(local_settings)])
    async def model_download_action(key: str, action: str, request: Request):
        if (request.headers.get("origin") != str(request.base_url).rstrip("/")
                or request.headers.get("sec-fetch-site") != "same-origin"
                or request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json"):
            raise HTTPException(403, detail="仅允许本机同源页面操作模型下载")
        if key != MODEL_ID or action not in {"start", "cancel"}:
            raise HTTPException(404, detail="未列入审核的模型或操作")
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 128:
                raise HTTPException(413, detail="模型操作请求过大")
            body.extend(chunk)
        try:
            payload = json.loads(body)
        except (UnicodeError, ValueError):
            raise HTTPException(400, detail="无效的模型操作") from None
        if type(payload) is not dict or set(payload) != {"confirmed"} or payload["confirmed"] is not True:
            raise HTTPException(400, detail="需要显式确认模型操作")
        if action == "start":
            if not model_download.start():
                raise HTTPException(409, detail="已有下载或正在清理的连接")
        else:
            model_download.cancel()
        return model_download.snapshot()

    @router.post("/api/lead-sheet/{mode}")
    def preview_sheet(mode:str, payload:dict):
        from studio_core.export.lead_sheet import systems
        try:
            bp = WishBlueprint.from_dict(payload,strict=True)
            if bp.total_bars()>2048:
                raise ValueError
            return {"svg":systems(bp,mode)}
        except (ValueError,KeyError,TypeError):
            raise HTTPException(400,detail="谱面数据无效") from None

    @router.get("/api/engines/status")
    def get_engines_status() -> dict[str, Any]:
        return {
            **audio_router.get_engines_status(),
            "model_routing": model_router.full_status_snapshot(),
        }

    @router.post("/api/engines/free-vram")
    def free_engines_vram() -> dict[str, Any]:
        result = audio_router.free_gpu_vram()
        return {
            "free_result": result,
            **audio_router.get_engines_status(),
            "model_routing": model_router.full_status_snapshot(),
        }

    @router.post("/api/engines/idle-policy")
    def update_engines_idle_policy(req: GPUIdlePolicyUpdateRequest) -> dict[str, Any]:
        result = audio_router.set_gpu_idle_policy(req.idle_unload_sec)
        return {
            "policy_result": result,
            **audio_router.get_engines_status(),
            "model_routing": model_router.full_status_snapshot(),
        }

    return local_settings


def register_live_routes(
    router: APIRouter, store: ProjectStore, copilot_hub: LiveCoPilotHub,
) -> None:
    # ------------------------------------------------------------------
    # Live Co-Pilot Bus (SSE Stream, Poll Fallback, UI Focus & Undo)
    # ------------------------------------------------------------------

    def _focus_depths(pid: str) -> dict[str, int]:
        try:
            return _history_depths(store.load_project(pid) if pid else None)
        except (FileNotFoundError, ValueError):
            return _history_depths(None)

    @router.get("/api/ui-focus")
    def get_ui_focus_state() -> dict[str, Any]:
        focus = copilot_hub.get_ui_focus()
        pid = focus.get("project_id", "")
        return {
            "ui_focus": focus,
            **_focus_depths(pid),
        }

    @router.post("/api/ui-focus")
    def report_ui_focus_state(req: UIFocusReportRequest) -> dict[str, Any]:
        focus = copilot_hub.update_ui_focus(
            project_id=req.project_id,
            active_section_id=req.active_section_id,
            active_tab=req.active_tab,
        )
        pid = focus.get("project_id", "")
        return {
            "ui_focus": focus,
            **_focus_depths(pid),
        }

    @router.get("/api/live-events/poll")
    def poll_live_events(since_seq: int = 0) -> dict[str, Any]:
        return copilot_hub.poll_since(since_seq=since_seq)

    @router.get("/api/live-events")
    async def stream_live_events() -> StreamingResponse:
        loop = asyncio.get_running_loop()
        seq_now, focus_now, queue = copilot_hub.subscribe(loop)

        async def _event_gen():
            try:
                hello = json.dumps({"seq": seq_now, "type": "connected", "ui_focus": focus_now}, ensure_ascii=False)
                yield f"data: {hello}\n\n"
                while True:
                    try:
                        evt = await asyncio.wait_for(queue.get(), timeout=15.0)
                        yield f"data: {json.dumps(evt, ensure_ascii=False)}\n\n"
                    except asyncio.TimeoutError:
                        yield ": heartbeat\n\n"
            finally:
                copilot_hub.unsubscribe(queue)

        return StreamingResponse(
            _event_gen(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )
