"""Phase B gates use disposable project, credential and worker roots."""
import asyncio
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import tempfile
import time
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET
import zipfile

from fastapi.testclient import TestClient
import numpy as np
import soundfile as sf

from backend.app import create_app
from scripts.benchmark_remix import loopback
from scripts.build_colab_notebook import notebook
from scripts.colab_worker_bootstrap import expired
from scripts.gpu_worker_server import create_gpu_worker_app, fingerprint_models
from studio_core import providers
from studio_core.audio.engine_router import AudioEngineRouter, recommend_tier
from studio_core.audio.vocal_guide import synthesize_formant_note
from studio_core.export.lead_sheet import render_lead_sheet_svg, render_lead_sheet_html
from studio_core.export.score import musicxml
from studio_core.export.export_suite import export_project_bundle
from studio_core.models import LyricToken, SectionSpec, WishBlueprint
from studio_core.prosody_guard import evaluate_and_align_section
from studio_core.wish_composer import compose_wish_blueprint
from tests.parallel_suite import load_tests

ROOT=Path(__file__).resolve().parents[1]


class PhaseB(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.token=secrets.token_urlsafe(32)
        env=patch.dict(os.environ,{"MUSEWISH_CONTROL_DIR":str(self.root/"control")})
        env.start()
        self.addCleanup(env.stop)
        for name in providers._KEYS.values():
            os.environ.pop(name,None)
        config=patch.object(providers,"_path",return_value=self.root/"user"/"providers.json")
        config.start()
        self.addCleanup(config.stop)

    def test_sheet(self):
        bp=compose_wish_blueprint("站台",form_preset="sketch_45s")
        sec=bp.sections[0]
        sec.lyric_tokens=[LyricToken("晚",phonetic="wan3",melisma=True,technique="airy"),
                          LyricToken("風","ja",phonetic_override="かぜ",beat_start=1),
                          LyricToken("mid","en","mid",2,2),LyricToken("行",beat_start=3,phonetic_override="háng")]
        bp.sections=[sec]
        svg=render_lead_sheet_svg(bp)
        ET.fromstring(svg)
        for val in ("wǎn","ka-ze","ˈmid","háng","[气]","~"):
            self.assertIn(val,svg)
        self.assertNotIn("<ellipse",render_lead_sheet_svg(bp,"jianpu"))
        self.assertIn("<ellipse",render_lead_sheet_svg(bp,"staff"))
        self.assertIn("@media print",render_lead_sheet_html(bp))
        xml=ET.fromstring(musicxml(bp))
        self.assertIn("háng",[e.text for e in xml.findall('.//lyric[@number="2"]/text')])

    def test_corrected_voice_and_g4(self):
        with TestClient(create_app(projects_dir=self.root/"projects")) as api:
            p=api.post("/api/wish",json={"wish_text":"雨伞","generate_variants":False,
                                        "form_preset":"sketch_45s"}).json()["project"]
            sec=SectionSpec("v","Verse","v",bars=1,lyrics_lines=["行行"],
                melody_notes=[dict(beat=i,pitch=65,duration=.5) for i in range(2)])
            evaluate_and_align_section(sec,language_mode="zh")
            before=synthesize_formant_note(sec.lyric_tokens[1],4000,16000,"female")
            sec.lyric_tokens[1].phonetic_override="háng"
            sec.lyric_tokens[1].technique="falsetto"
            response=api.patch("/api/projects/"+p["project_id"]+"/blueprint",
                json={"sections":[sec.to_dict()],"expected_revision":p["revision"]}).json()
            self.assertIn("score",response["g4"])
            bp=WishBlueprint.from_dict(response["project"]["blueprint"])
            tok=bp.sections[0].lyric_tokens[1]
            self.assertEqual((tok.tone_or_stress,tok.technique),(2,"falsetto"))
            self.assertFalse(np.array_equal(before,synthesize_formant_note(tok,4000,16000,"female")))
            self.assertIn("行 háng",AudioEngineRouter().build_core2_generation_payload(bp)["timestamped_lyrics"])

    def test_mora_and_mixed_lyrics(self):
        from studio_core.readings import singing_lines
        from studio_core.prosody_guard import tokenize_multilingual_line
        line="行，midnight train!"
        sec=SectionSpec("v","Verse","v",bars=1,lyrics_lines=[line],lyric_tokens=tokenize_multilingual_line(line))
        sec.lyric_tokens[0].phonetic_override="háng"
        self.assertEqual(list(singing_lines(sec,"zh_en")),["háng ，midnight train!"])
        tok=LyricToken("風","ja",phonetic_override="かぜ")
        whole=synthesize_formant_note(tok,4001,16000)
        tok.phonetic_override="か"
        self.assertEqual(len(whole),4001)
        np.testing.assert_allclose(whole[:2000],synthesize_formant_note(tok,2000,16000))

    def test_sidebar_engine_revision(self):
        from argparse import Namespace
        from backend._project_bridge import run
        with TestClient(create_app(projects_dir=self.root/"projects")) as api:
            p=api.post("/api/wish",json={"wish_text":"单车","generate_variants":False}).json()["project"]
            args=Namespace(action="engine",engine="cosyvoice_2",projects_dir=self.root/"projects",
                           project_id=p["project_id"],revision=p["revision"])
            self.assertEqual(run(args),0)
            self.assertEqual(run(args),2)
            current=api.get("/api/projects/"+p["project_id"]).json()["project"]
            self.assertEqual(current["engine_mode"],"cosyvoice_2")

    def test_provider_isolation(self):
        with TestClient(create_app(projects_dir=self.root/"projects")) as api:
            url="/api/engines/providers"
            data={"gpu_url":"https://worker.invalid","gpu_token":self.token,"llm_key":self.token}
            self.assertEqual(api.post(url,json=data,headers={"origin":"null"}).status_code,403)
            api.post(url,json=data).raise_for_status()
            status=api.get(url).json()
            self.assertTrue(status["gpu"]["configured"])
            self.assertEqual(status["llm"]["mask"],"sk-****")
            self.assertNotIn(self.token,json.dumps(status))
            self.assertNotIn("worker.invalid",json.dumps(status))
            api.post(url,json={"gpu_url":"https://new.invalid"}).raise_for_status()
            self.assertFalse(api.get(url).json()["gpu"]["configured"])
            for bad in ("http://example.org","https://a@b","https://a/?secret","file:///c","https://a#b"):
                self.assertEqual(api.post(url,json={"gpu_url":bad}).status_code,400)

    def test_worker_lifetime(self):
        os.environ["MUSEWISH_WORKER_TOKEN"]=self.token
        app=create_gpu_worker_app(models_dir=self.root,device="cpu")
        with TestClient(app) as c:
            self.assertEqual(c.get("/health").status_code,401)
            self.assertEqual(c.post("/v1/shutdown").status_code,401)
            app.state.last_request=time.monotonic()-1801
            self.assertTrue(expired(app.state,30))
            c.headers.update({"Authorization":"Bearer "+self.token})
            c.get("/health").raise_for_status()
            self.assertFalse(expired(app.state,30))
            c.post("/v1/shutdown").raise_for_status()
            self.assertTrue(expired(app.state,30))

    def test_real_http_remote_dry_and_byok(self):
        from fastapi import FastAPI,Request
        app=FastAPI()
        calls=[]
        @app.middleware("http")
        async def check(r:Request,next_handler):
            self.assertEqual(r.headers["authorization"],"Bearer "+self.token)
            return await next_handler(r)
        @app.get("/health")
        def health():
            return {"status":"ok","models":["cosyvoice_2"]}
        @app.post("/v1/chat/completions")
        def chat(payload:dict):
            return {"choices":[{"message":{"content":json.dumps({"ok":True})}}]}
        @app.post("/v1/cosyvoice/synthesize")
        def vocal(payload:dict):
            calls.append(payload)
            buf=io.BytesIO()
            t=np.arange(round(44100*payload["duration_seconds"]))/44100
            sf.write(buf,np.tile(.1*np.sin(440*np.pi*t)[:,None],(1,2)),44100,format="WAV")
            raw=buf.getvalue()
            return {"audio_base64":base64.b64encode(raw).decode(),"dry_vocal":True,"debug":self.token,
                    "audio_sha256":hashlib.sha256(raw).hexdigest()}
        with TestClient(create_app(projects_dir=self.root/"projects")) as api:
            p=api.post("/api/wish",json={"wish_text":"站台","form_preset":"sketch_45s","generate_variants":False}).json()["project"]
            path="/api/projects/"+p["project_id"]
            sec=SectionSpec("v","Verse","v",bars=1,lyrics_lines=["行"],lyric_tokens=[LyricToken("行",phonetic_override="háng")])
            api.patch(path+"/blueprint",json={"sections":[sec.to_dict()]}).raise_for_status()
            mode={"engine_mode":"remote_cosyvoice_2"}
            with loopback(app) as request:
                base=request.base_url
                providers.save_config(dict(gpu_url=base,gpu_token=self.token,llm_url=base+"/v1",llm_key=self.token))
                self.assertTrue(providers.RemoteGPUWorkerAdapter().worker_status()["online"])
                self.assertTrue(asyncio.run(providers.OpenAICompatLLMProvider().complete_structured("test","test"))["ok"])
                res=api.post(path+"/render",json=mode)
                res.raise_for_status()
                self.assertNotIn(self.token,res.text)
                self.assertNotIn("guide_wav_path",calls[0])
                self.assertTrue(calls[0]["guide_audio_base64"])
            api.patch(path+"/tracks/vocal",json={"gain_db":-4}).raise_for_status()
            data=api.post(path+"/render",json=mode).json()["render_result"]
            self.assertTrue(data["remixed"])
            for file in (self.root/"projects").rglob("*.json"):
                self.assertNotIn(self.token,file.read_text(encoding="utf8"))
                self.assertNotIn(base,file.read_text(encoding="utf8"))

    def test_remote_stream_demucs_offline_release(self):
        os.environ["MUSEWISH_WORKER_TOKEN"]=self.token
        worker=create_gpu_worker_app(models_dir=self.root,device="cpu")
        mgr=worker.state.gpu_manager
        for rel in ("ACE-Step/checkpoints/acestep-v15-turbo/model.safetensors","Demucs/955717e8-8726e21a.th"):
            target=self.root/rel
            target.parent.mkdir(parents=True)
            target.write_bytes(rel.encode())
        def run_slot(engine,identity,operation,**kwargs):
            if engine=="alchemy":
                return {k:tone*(i+1)*.1 for i,k in enumerate(("drums","bass","other","vocals"))}
            self.assertEqual(engine,"ace_step_1_5")
            return tone,44100,{}
        with TestClient(create_app(projects_dir=self.root/"projects")) as api:
            p=api.post("/api/wish",json={"wish_text":"雨巷","generate_variants":False}).json()["project"]
            path="/api/projects/"+p["project_id"]
            sec=SectionSpec("v","Verse","v",bars=1,lyrics_lines=["行"])
            p=api.patch(path+"/blueprint",json={"sections":[sec.to_dict()]}).json()["project"]
            seconds=WishBlueprint.from_dict(p["blueprint"]).duration_seconds()
            tone=np.tile(.3*np.sin(np.arange(round(44100*seconds))[:,None]*.04),(1,2))
            mode={"engine_mode":"remote_gpu","sample_rate":44100}
            with patch.object(mgr,"_with_slot",side_effect=run_slot),loopback(worker) as request:
                providers.save_config(dict(gpu_url=request.base_url,gpu_token=self.token,tier=2))
                response=api.post(path+"/render",json=mode)
                response.raise_for_status()
                self.assertTrue(response.json()["render_result"]["stems_split"])
                self.assertNotIn(self.token,response.text)
            api.patch(path+"/tracks/bass",json={"gain_db":-5}).raise_for_status()
            remixed=api.post(path+"/render",json=mode).json()["render_result"]
            self.assertTrue(remixed["remixed"])
            result=api.post(path+"/export",json=mode).json()["export_result"]
            cert=json.loads(Path(result["provenance_json"]).read_text(encoding="utf8"))
            self.assertEqual([r["model"] for r in cert["neural_model_checkpoints"]],["ace_step_1_5","demucs_v4"])
            for file in (self.root/"projects").rglob("*"):
                if file.is_file() and file.suffix in (".html",".json",".svg",".musicxml"):
                    self.assertNotIn(self.token.encode(),file.read_bytes())
                    self.assertNotIn(request.base_url.encode(),file.read_bytes())

    def test_local_tier2_stream(self):
        from studio_core.audio.engine_router import LocalGPUModelAdapter, GREEN_ENGINE_CATALOG
        worker=create_gpu_worker_app(models_dir=self.root,device="cpu")
        buf=io.BytesIO()
        sf.write(buf,np.full((44100,2),.01),44100,format="WAV")
        tracks={k:buf.getvalue() for k in ("master","vocals","drums","bass","other")}
        with patch.object(worker.state.gpu_manager,"execute_render",return_value={"tracks":tracks}) as task:
            with loopback(worker) as request:
                adapter=LocalGPUModelAdapter(base_url=request.base_url)
                self.assertTrue(adapter.probe_health()["online"])
                result=adapter.invoke_render(GREEN_ENGINE_CATALOG["ace_step_1_5"],
                    {"auto_split_stems":True,"vram_tier":2,"duration_seconds":1},self.root/"master.wav")
                self.assertTrue(task.call_args.kwargs["streaming"])
                self.assertEqual(len(result["worker_meta"]["separated_audio"]),4)

    def test_certificate(self):
        bp=compose_wish_blueprint("站台",genre_pack_id="indie_folk_ballad",form_preset="sketch_45s")
        bp.sections=bp.sections[:2]
        result=export_project_bundle(bp,self.root/"release",sample_rate=16000)
        cert=json.loads(Path(result["provenance_json"]).read_text(encoding="utf8"))
        self.assertTrue(cert["acoustic_sample_packs"])
        self.assertEqual(cert["neural_model_checkpoints"],[])
        signature=cert.pop("signature_sha256")
        self.assertEqual(signature,hashlib.sha256(json.dumps(cert,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest())
        for ext in ("html","svg"):
            name="lead_sheet."+ext
            self.assertEqual(cert["files_sha256"][name],hashlib.sha256((self.root/"release"/name).read_bytes()).hexdigest())
        weights=self.root/"OpenVoice/checkpoints_v2/converter/checkpoint.pth"
        weights.parent.mkdir(parents=True)
        weights.write_bytes(b"fixture")
        self.assertEqual(fingerprint_models(self.root,"openvoice_v2",False)[0]["sha256"],hashlib.sha256(b"fixture").hexdigest())

    def test_deployment(self):
        self.assertEqual([recommend_tier(x) for x in (0,3,6,8,10,16,40)],[0,0,1,1,1,2,2])
        nb=json.loads((ROOT/"notebooks/musewish_colab_gpu_worker.ipynb").read_text(encoding="utf8"))
        self.assertEqual(nb,notebook())
        source="".join(nb["cells"][-1]["source"])
        compile(source,"colab","exec")
        self.assertIn("finally:\n    runtime.unassign()",source)
        self.assertFalse(nb["cells"][-1]["outputs"])
        conf=json.loads((ROOT/"desktop-tauri/tauri.conf.json").read_text(encoding="utf8"))
        self.assertEqual(conf["app"]["windows"][0]["url"],"http://127.0.0.1:8765")
