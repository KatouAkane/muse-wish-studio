"""Local performance, character and publication routes."""
import asyncio
import base64
import re
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError
from starlette.concurrency import run_in_threadpool

from studio_core import character
from studio_core.audio import live_recorder as live, pitch_tuner
from studio_core.export import ffmpeg_local
from studio_core.export.album_mastering import build_album
from studio_core.export.storyboard_grid import storyboard
from studio_core.models import compute_blueprint_hash
from studio_core.safe_fs import (safe_read_bytes, safe_write_bytes_atomic, safe_open_read_binary,
                                 sha256_bytes, safe_write_via_callback_atomic)

from .project_store import RevisionConflictError


class Tune(BaseModel):
    revision:int
    section:str=""
    strength:float=Field(1,ge=0,le=1)
    blob:int|None=None
    target:int|None=None


class PhraseTune(Tune):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: int = Field(ge=1)
    section: str = Field(min_length=1, max_length=80)
    blob: int = Field(ge=0)
    target: int = Field(ge=24, le=100)


class WidePocket(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1, strict=True)
    confirm_apply: StrictBool


class RetainedHarmony(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1, strict=True)
    confirm_apply: StrictBool
    section_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")
    take_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class Voice(BaseModel):
    revision:int
    voice_id:str=Field(pattern=r"^voice_[a-f0-9]{32}$")
    remote:bool=False


class Album(BaseModel):
    title:str=Field(min_length=1,max_length=100)
    producer:str=Field(max_length=100)
    ids:list[str]=Field(min_length=2,max_length=12)
    target:float=Field(-14,ge=-24,le=-9)
    natural:bool=False
    gap:float=Field(2,ge=.5,le=4)
    crossfade:float|None=Field(None,ge=0,le=6)


class Video(BaseModel):
    revision:int
    template:Literal["vinyl","portrait","art"]
    uhd:bool=False
    readings:bool=True


def register(app,store,router,snapshot,render,view,sem,local,temp):
    api=APIRouter(prefix="/api",dependencies=[Depends(local)])
    path="/projects/{pid}"

    slots=asyncio.Semaphore(2)

    def stage(raw,limit):
        with temp("mw_import_") as folder:
            safe_write_bytes_atomic(folder,"input.bin",raw)
            return safe_read_bytes(folder,"input.bin",max_bytes=limit)

    async def upload(request,limit):
        async with slots:
            raw=bytearray()
            async for chunk in request.stream():
                if len(raw)+len(chunk)>limit:
                    raise HTTPException(413,"素材超过大小上限")
                raw.extend(chunk)
            return await run_in_threadpool(stage,raw,limit)

    def source(pid,revision=None,dry=True):
        p=snapshot(pid,revision)
        c=p.render_manifests.get("audio") or {}
        gen=c.get("generation_id","")
        if (not re.fullmatch(r"gen_\d{8}_\d{6}_[0-9a-f]{8}",gen) or
            c.get("generation_dir")!="audio/"+gen or dry and not c.get("dry_digest") or
            c.get("active_variant")!=p.active_variant or c.get("blueprint_hash")!=compute_blueprint_hash(p.blueprint)):
            raise HTTPException(409,"请先按当前编曲渲染母带与分轨")
        return p,c,store.projects_dir/p.project_id/"audio"/gen

    def master(root,c):
        raw=safe_read_bytes(root,"master.wav",max_bytes=256<<20)
        if sha256_bytes(raw)!=c["master"]["sha256"]:
            raise ValueError("母带校验失败")
        return raw

    def edit(pid,revision,track,operation,*,owned=False,prior_take=None):
        with sem:
            p,c,root=source(pid,revision)
            try:
                source_proof, captured_take = None, None
                if owned and c["engine_mode"] == "symbolic_whitebox" and not p.blueprint.game_loop_mode:
                    source_proof,x,meta,captured_take=live.capture_symbolic_edit(store,p,c,track,prior_take)
                else:
                    x,meta=live.read_dry(root,c,track)
                sr=c["sample_rate"]
                info=operation(p.blueprint,x,sr,root,c,meta,captured_take)
                token=live.pending.set(dict(info,track=track,ownership=source_proof))
                try:
                    _,qa,_=render(store,router,p,c["engine_mode"],sr,c.get("prefer_edge_tts",False),
                                  False,True,remix_revision=revision)
                finally:
                    live.pending.reset(token)
                return dict(view(pid),qa_report=qa,offset_ms=info.get("offset"))
            except RevisionConflictError as exc:
                raise HTTPException(409,"工程版本已变更，请重试") from exc
            except (ValueError,OSError,RuntimeError) as exc:
                raise HTTPException(400,str(exc)) from exc

    async def preview_body(request, limit):
        # Unlike the import/commit path this must not create even a temporary file.
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > limit:
                raise HTTPException(413, "试听素材超过大小上限")
            raw.extend(chunk)
        return bytes(raw)

    def audition(pid, revision, section, anchor, operation):
        """Render just the selected lyric line as dry PCM, never a project generation."""
        from studio_core.audio.offline_synth import encode_stereo_wav

        with sem:
            try:
                p, c, root = source(pid, revision)
                bp, sr = p.blueprint, c["sample_rate"]
                if (c.get("engine_mode") != "symbolic_whitebox" or bp.game_loop_mode
                        or bp.vocal_gender == "instrumental" or not 8000 <= sr <= 96000):
                    raise HTTPException(409, "仅支持本地合成主唱乐句")
                matches = [s for s in bp.sections if s.id == section]
                if len(matches) != 1 or matches[0].locked:
                    raise HTTPException(422, "请选择未锁定段落")
                words = storyboard(bp)["words"]
                if not 0 <= anchor < len(words):
                    raise HTTPException(422, "乐句不存在")
                word = words[anchor]
                if word["section"] != section or type(word["line"]) is not int:
                    raise HTTPException(422, "乐句与段落不匹配")
                row = [w for w in words if w["section"] == section and w["line"] == word["line"]]
                # The same pinned dry stem and DSP as the commit, including alignment,
                # punch edges, F0 context and global word numbering. No bus or pending.set.
                _, x, meta, _ = live.capture_symbolic_edit(store, p, c, "vocal")
                a, b = live.window(bp, section, sr, len(x))
                lo = max(a, round(min(w["start_ms"] for w in row)*sr/1000))
                hi = min(b, round(max(w["end_ms"] for w in row)*sr/1000))
                if not 0 < hi-lo <= 12*sr:
                    raise HTTPException(422, "乐句范围无效或超过 12 秒")
                y = operation(bp, x, sr, root, c, meta, None)["samples"]
                raw = encode_stereo_wav(y[lo:hi], sr)
                with store.stable_audio_snapshot(p) as (current, _):
                    if current.render_manifests.get("audio") != c:
                        raise HTTPException(409, "工程音频已变更，请重试")
                    return Response(raw, media_type="audio/wav", headers={
                        "Cache-Control": "no-store", "X-Revision": str(p.revision),
                        "X-Start-Frame": str(lo), "X-End-Frame": str(hi),
                        "X-Content-Type-Options": "nosniff"})
            except RevisionConflictError as exc:
                raise HTTPException(409, "工程版本已变更，请重试") from exc
            except (ValueError, OSError, RuntimeError, KeyError, TypeError) as exc:
                raise HTTPException(400, "无法试听当前主唱乐句") from exc

    def take_operation(track, section, take, offset, auto, gate, raw, *, keep_clip=True):
        key=track+":"+section
        def operation(bp,x,sr,root,c,meta,captured_take):
            a,b=live.window(bp,section,sr,len(x))
            # Keep the original boundary samples so selecting the same take
            # repeatedly never sums a previous crossfade into the next one.
            edges=None
            if section:
                n=min(round(.018*sr),(b-a)//2)
                import numpy as np
                edges=meta.get("punch_edges",{}).get(key)
                if edges:
                    saved=np.frombuffer(base64.b64decode(edges,validate=True),dtype="<f4").reshape(2,n,2)
                    x[a:a+n],x[b-n:b]=saved
                else:
                    edges=base64.b64encode(np.stack([x[a:a+n],x[b-n:b]]).astype("<f4").tobytes()).decode("ascii")
            if take:
                y=captured_take if captured_take is not None else live.read_dry(root,c,track,key,take)[0]
                actual=0
            else:
                if not keep_clip:
                    from io import BytesIO
                    import soundfile as sf
                    from studio_core.audio.engine_router import _parse_wav_container_header
                    if raw[:4] != b"fLaC":
                        _parse_wav_container_header(raw, "preview")
                    hdr = sf.info(BytesIO(raw))
                    if not 8000 <= hdr.samplerate <= 192000 or not 0 < hdr.frames <= 30*hdr.samplerate:
                        raise ValueError("试听录音格式或时长越界")
                y,actual=live.align(live.decode(raw,sr),x[a:b],sr,offset,auto,gate)
            if len(y)!=b-a:
                raise ValueError("录音时长与段落不符")
            return dict(samples=live.punch(x,y,a,sr) if section else y,key=key,edges=edges,
                        clip=None if take or not keep_clip else live.wav(y,sr),offset=actual)
        return key, operation

    @api.post(path+"/takes")
    async def takes(pid:str,request:Request,revision:int,track:str="vocal",section:str="",take:int=0,
                    offset:int=0,auto:bool=False,gate:float=-60):
        raw=None if take else await upload(request,live.MAX_AUDIO)
        key,operation=take_operation(track,section,take,offset,auto,gate,raw)
        return await run_in_threadpool(edit,pid,revision,track,operation,owned=True,
                                       prior_take=(key,take) if take else None)

    @api.post(path+"/takes-preview")
    async def takes_preview(pid: str, request: Request, revision: int, section: str, anchor: int,
                            track: str = "vocal", take: int = 0, offset: int = 0,
                            auto: bool = False, gate: float = -60):
        query = request.query_params
        if (not 0 < len(section) <= 80 or track != "vocal" or take != 0 or revision < 1 or anchor < 0
                or set(query) - {"section", "revision", "anchor", "track", "take", "offset", "auto", "gate"}
                or any(len(query.getlist(key)) != 1 for key in query)):
            raise HTTPException(422, "仅支持指定段落的新主唱录音")
        async with slots:
            raw = await preview_body(request, 16 << 20)
            _, op = take_operation(track, section, 0, offset, auto, gate, raw, keep_clip=False)
            return await run_in_threadpool(audition, pid, revision, section, anchor, op)

    @api.get(path+"/vocal-pitch")
    def pitch(pid:str,section:str=""):
        with sem:
            p,c,root=source(pid)
            try:
                x,_=live.read_dry(root,c,"vocal")
                return dict(revision=p.revision,blobs=pitch_tuner.analyze(x,c["sample_rate"],p.blueprint,section))
            except (OSError,ValueError) as exc:
                raise HTTPException(400,str(exc)) from exc

    def tune_operation(q):
        return lambda bp, x, sr, *_: dict(samples=pitch_tuner.tune(
            x, sr, bp, q.strength, q.section, q.blob, q.target))

    @api.post(path+"/vocal-tune")
    def tune(pid:str,q:Tune):
        return edit(pid, q.revision, "vocal", tune_operation(q), owned=True)

    @api.post(path+"/vocal-tune-preview")
    async def vocal_tune_preview(pid: str, request: Request):
        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
            raise HTTPException(415, "需要 JSON 修音参数")
        async with slots:
            try:
                q = PhraseTune.model_validate_json(await preview_body(request, 1024))
            except ValidationError:
                raise HTTPException(422, "请指定当前版本、段落、音块与目标音高") from None
            return await run_in_threadpool(audition, pid, q.revision, q.section, q.blob, tune_operation(q))

    @api.post(path+"/wide-vocal-pocket")
    def wide_pocket(pid: str, q: WidePocket):
        from studio_core.audio.remix import WIDE_CHORD_POCKET_SIGNATURE
        from studio_core.dry_ownership import OWNER_SCHEMA

        if q.confirm_apply is not True:
            raise HTTPException(400, "请明确确认本次宽频避让")
        with sem:
            try:
                p, c, _ = source(pid, q.revision)
                bp = p.blueprint
                if (c.get("engine_mode") != "symbolic_whitebox" or bp.game_loop_mode
                        or bp.vocal_gender == "instrumental" or any(s.locked for s in bp.sections)
                        or type(c.get("dry_owner_schema")) is not int or c["dry_owner_schema"] != OWNER_SCHEMA):
                    raise HTTPException(409, "宽频避让仅用于没有锁定段落的本地已验证干声")
                solo = any(t.solo for t in bp.tracks_mix)
                active = [t for t in bp.tracks_mix if (t.solo if solo else not t.mute)]
                chords = [t for t in active if t.name == t.role == "chords" and t.vocal_pocket_duck > 0]
                vocals = [t for t in active if t.name == t.role == "vocal"]
                if len(chords) != 1 or len(vocals) != 1:
                    raise HTTPException(409, "宽频避让需要有效的主唱和既有和弦伴奏")
                _, qa, _ = render(store, router, p, "symbolic_whitebox", c["sample_rate"],
                                  c.get("prefer_edge_tts", False), False, True, remix_revision=q.revision,
                                  wide_chord_pocket=True)
            except RevisionConflictError as exc:
                raise HTTPException(409, "工程版本已变更，请重试") from exc
            except (ValueError, OSError, RuntimeError) as exc:
                raise HTTPException(409, "未提交宽频避让：当前干声校验失败或和弦音轨未改变") from exc
            return dict(view(pid), qa_report=qa, pocket_profile=WIDE_CHORD_POCKET_SIGNATURE)

    def retained_harmony_source(pid, revision):
        from studio_core.audio.remix import mix_signatures

        p, c, _ = source(pid, revision)
        if (c.get("engine_mode") != "symbolic_whitebox" or c.get("prefer_edge_tts") is not False
                or p.blueprint.game_loop_mode or p.blueprint.vocal_gender == "instrumental"
                or c.get("mix_signatures") != mix_signatures(p.blueprint)
                or c.get("master_automation") != p.blueprint.automation_lanes.get("master", {})
                or c.get("master_preset") != p.blueprint.master_preset
                or c.get("switches") != [[t.mute, t.solo] for t in p.blueprint.tracks_mix]):
            raise HTTPException(409, "Harmony needs the current local legacy-mix audio")
        return p, c

    @api.get(path+"/retained-harmony-context")
    def retained_harmony_context(pid: str, request: Request):
        from studio_core.dry_ownership import OWNER_SCHEMA, read_active_index

        no_store = {"Cache-Control": "no-store"}
        query = request.query_params
        revisions, sections = query.getlist("revision"), query.getlist("section_id")
        if (set(query) != {"revision", "section_id"} or len(revisions) != 1 or len(sections) != 1
                or not re.fullmatch(r"[1-9][0-9]{0,15}", revisions[0])
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", sections[0])):
            raise HTTPException(422, "需提供当前工程版本与段落", headers=no_store)
        revision, section_id = int(revisions[0]), sections[0]
        if revision > 9007199254740991:
            raise HTTPException(422, "工程版本超出支持范围", headers=no_store)
        try:
            p, c = retained_harmony_source(pid, revision)
            bp = p.blueprint
            sections = [s for s in bp.sections if s.id == section_id]
            if len(sections) != 1 or any(s.locked for s in bp.sections):
                raise ValueError("Ineligible Harmony section")
            section = sections[0]
            notes = section.track_notes.get("harmony") or []
            pitch = notes[0].get("pitch") if len(notes) == 1 else None
            if type(pitch) is not int or not 40 <= pitch <= 76:
                raise ValueError("Ineligible Harmony note")
            beat, length = notes[0].get("beat"), notes[0].get("duration")
            section_beats = section.bars*bp.beats_per_bar()
            sr = c.get("sample_rate")
            if (type(sr) is not int or not 16000 <= sr <= 48000
                    or type(beat) not in (float, int) or type(length) not in (float, int)
                    or not 0 <= beat < section_beats or not 0 < length <= section_beats-beat
                    or not .35 <= length*(60./max(48, int(bp.bpm))) <= 2):
                raise ValueError("Ineligible Harmony note span")
            solo = any(t.solo for t in bp.tracks_mix)
            for name in ("vocal", "harmony"):
                specs = [t for t in bp.tracks_mix if t.name == name == t.role]
                if (len(specs) != 1 or not (specs[0].solo if solo else not specs[0].mute)
                        or specs[0].active_sections and not (
                            {section.id, section.kind} & set(specs[0].active_sections))):
                    raise ValueError("Ineligible Harmony or lead track")
            with store.stable_audio_snapshot(p) as (current, audio):
                if current.render_manifests.get("audio") != c:
                    raise ValueError("Stale Harmony context")
                index = read_active_index(audio, c, expected_tracks=c["stems"])
                if index.version != OWNER_SCHEMA or not {"harmony", "vocal"}.issubset(index.tracks):
                    raise ValueError("Unowned Harmony context")
                takes = index.mutable_metadata().get("takes", {})
                row = takes.get("vocal:"+section_id, ())
                if len(row) > 3 or any(key.startswith("harmony:") and entries for key, entries in takes.items()):
                    raise ValueError("Blocked Harmony context")
                choices = [{"ordinal": i, "take_sha256": digest} for i, digest in enumerate(row, 1)
                           if digest in index.clips]
                if len(choices) != len(row):
                    raise ValueError("Unowned Harmony take")
        except HTTPException as exc:
            code = 404 if exc.status_code == 404 else 409
            raise HTTPException(code, "当前版本没有可核对的和声录音", headers=no_store) from None
        except (RevisionConflictError, KeyError, OSError, RuntimeError, TypeError, ValueError):
            raise HTTPException(409, "请核对当前谱面、段落与留存录音", headers=no_store) from None
        return JSONResponse({"revision": revision, "section_id": section_id, "generation_id": c["generation_id"],
                             "note_midi": pitch, "takes": choices}, headers=no_store)

    @api.post(path+"/retained-harmony")
    async def retained_harmony(pid: str, request: Request):
        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
            raise HTTPException(415, "Expected a small JSON confirmation")
        raw = bytearray()
        async for block in request.stream():
            if len(raw)+len(block) > 1024:
                raise HTTPException(413, "Harmony confirmation exceeds its size limit")
            raw.extend(block)
        try:
            q = RetainedHarmony.model_validate_json(raw)
        except ValidationError:
            raise HTTPException(422, "Invalid Harmony confirmation or retained take digest") from None
        if q.confirm_apply is not True:
            raise HTTPException(400, "Confirm this retained Harmony edit explicitly")

        def apply_note():
            if not sem.acquire(blocking=False):
                raise HTTPException(503, "No local DSP slot is available for Harmony")
            try:
                p, c = retained_harmony_source(pid, q.revision)
                edit = live._prepare_retained_harmony(store, p, c, q.section_id, q.take_sha256)
                token = live.pending.set(edit)
                try:
                    _, qa, _ = render(store, router, p, "symbolic_whitebox", c["sample_rate"],
                                      False, False, True, remix_revision=q.revision)
                finally:
                    live.pending.reset(token)
                return dict(view(pid), qa_report=qa, harmony_profile="retained-single-note/1")
            except RevisionConflictError as exc:
                raise HTTPException(409, "The project changed before Harmony could be committed") from exc
            except (KeyError, OSError, RuntimeError, TypeError, ValueError):
                raise HTTPException(409, "Harmony was not committed: check the score, owned take, current mix and edit budget") from None
            finally:
                sem.release()

        return await run_in_threadpool(apply_note)

    @api.post(path+"/convert-recording")
    def convert(pid:str,q:Voice):
        def operation(bp,x,sr,root,c,meta,_captured_take):
            if not c.get("live_vocal"):
                raise ValueError("请先实录或修音")
            with temp("mw_convert_") as folder:
                y,records=router.convert_recording(bp,x,sr,q.voice_id,q.remote,folder)
            return dict(samples=y,checkpoints=records,remote=q.remote,voice_id=q.voice_id)
        return edit(pid,q.revision,"vocal",operation)

    @api.post("/wish/import-character-dna")
    async def dna(request:Request):
        try:
            return {"characters":character.profiles(await upload(request,256<<10))}
        except (ValueError,RecursionError) as exc:
            raise HTTPException(400,"角色设定格式无效") from exc

    @api.get("/wish/locked-reference/{filename}")
    def reference(filename:str):
        if not re.fullmatch(r"[\w ()-]{1,125}\.(png|jpe?g)",filename,re.I):
            raise HTTPException(400,"无效的原画文件名")
        try:
            raw=safe_read_bytes(store.projects_dir,"_character_refs/"+filename,max_bytes=character.MAX_IMAGE)
            if raw.startswith(b"\xff\xd8\xff") and raw.endswith(b"\xff\xd9"):
                return Response(raw,media_type="image/jpeg",headers={"X-Content-Type-Options":"nosniff"})
            return Response(character.checked_png(raw),media_type="image/png")
        except (OSError,ValueError):
            raise HTTPException(404,"请手动选择授权原画") from None

    @api.post(path+"/cover")
    async def cover(pid:str,request:Request):
        p=snapshot(pid,None)
        try:
            raw=character.checked_png(await upload(request,character.MAX_IMAGE))
            safe_write_bytes_atomic(store.projects_dir,p.project_id+"/cover_art.png",raw)
            return {"sha256":sha256_bytes(raw)}
        except (ValueError,OSError) as exc:
            raise HTTPException(400,"无效的封面") from exc

    @api.get(path+"/mv")
    def preview(pid:str):
        p,c,root=source(pid,dry=False)
        try:
            ready = ffmpeg_local.select() is not None
        except (OSError, ValueError):
            ready = False
        return dict(grid=storyboard(p.blueprint),ffmpeg=ready,
                    cover=(root.parent.parent/"cover_art.png").is_file())

    @api.post(path+"/jobs/mv",status_code=202)
    def video(pid:str,q:Video):
        from studio_core.export.mv_renderer import encode
        p,c,root=source(pid,q.revision,False)
        try:
            selection = ffmpeg_local.select()
        except (OSError, ValueError):
            raise HTTPException(409,"所选 FFmpeg 不可用，请重新自检或恢复 PATH") from None
        if selection is None:
            raise HTTPException(409,"本机 PATH 未检测到 FFmpeg")
        def run():
            filename="mv_"+uuid.uuid4().hex+".mp4"
            with sem,temp("mw_video_") as folder:
                raw=master(root,c)
                cover=None
                if q.template!="vinyl":
                    try:
                        cover=character.checked_png(safe_read_bytes(store.projects_dir,pid+"/cover_art.png",
                                                                    max_bytes=character.MAX_IMAGE))
                    except FileNotFoundError:
                        if q.template=="art":
                            raise ValueError("请先上传插画")
                def writer(f):
                    encode(folder,raw,storyboard(p.blueprint),q.template,q.uhd,q.readings,cover,f,selection=selection)
                safe_write_via_callback_atomic(store.projects_dir,pid+"/"+filename,writer)
            return dict(url=f"/api/projects/{pid}/files/{filename}")
        return app.state.jobs.submit(pid,run)

    @api.post(path+"/jobs/album",status_code=202)
    def album(pid:str,q:Album):
        if len(set(q.ids))!=len(q.ids):
            raise HTTPException(400,"请勿重复添加同一工程")
        sources=[]
        for identity in q.ids:
            p,c,root=source(identity,dry=False)
            if not p.qa_report.get("passed") or p.qa_report.get("blueprint_hash")!=c.get("blueprint_hash"):
                raise HTTPException(409,"请先完成曲目质检 · "+p.blueprint.title)
            if p.blueprint.provenance.get("originality_guard",{}).get("status") in ("collision","review_required"):
                raise HTTPException(409,"存在待复核曲目")
            sections=p.blueprint.sections
            energy=sum(s.energy*s.bars for s in sections)/max(1,p.blueprint.total_bars())
            sources.append(dict(id=p.project_id,title=p.blueprint.title,credential=c,energy=energy,
                                load=lambda r=root,m=c:master(r,m)))
        def run():
            with sem:
                name=build_album(store.projects_dir,sources,q.title,q.producer,q.target,q.natural,q.gap,q.crossfade)
            return dict(url="/api/albums/"+name+"/album.zip",directory=name)
        return app.state.jobs.submit(pid,run)

    @api.get("/albums/{name}/album.zip")
    def download(name:str):
        if not re.fullmatch(r"alb_\d{8}_\d{6}_[\w-]+_[0-9a-f]{10}",name):
            raise HTTPException(400,"专辑标识无效")
        def chunks():
            with safe_open_read_binary(store.projects_dir,f"_albums/{name}/album.zip") as f:
                while block:=f.read(1<<20):
                    yield block
        return StreamingResponse(chunks(),media_type="application/zip",
                                 headers={"Content-Disposition":"attachment; filename=album.zip"})
    app.include_router(api)
