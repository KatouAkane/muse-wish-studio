"""Phase D end-to-end fixtures. No user project, external encoder or model required."""
import base64
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile
import zlib
import struct

from fastapi.testclient import TestClient
import numpy as np
import soundfile as sf
from backend.app import create_app
from studio_core.audio import live_recorder as live, pitch_tuner
from studio_core.audio.engine_router import AudioEngineRouter
from studio_core.audio.offline_synth import true_peak_4x
from studio_core.audio_qa_gate import measure_integrated_lufs
from studio_core.character import profiles, checked_png
from studio_core.export import album_mastering as album, mv_renderer as mv
from studio_core.export.storyboard_grid import storyboard, impacts
from studio_core.models import WishBlueprint, SectionSpec, LyricToken


def fixture():
    return WishBlueprint("书店","下雨",bpm=120,sections=[
        SectionSpec("v","Verse","主歌",1,lyrics_lines=["雨"],lyric_tokens=[
            LyricToken("雨",beat_start=.2,duration_beats=1.5,midi_pitch=69)])])


def tone(sr=16000,hz=415.3,level=.1):
    t=np.arange(2*sr)/sr
    return np.repeat((level*np.sin(2*np.pi*hz*t+.3*np.sin(32*t)))[:,None],2,axis=1)


class PhaseD(unittest.TestCase):
    def test_live_gate_and_equal_power(self):
        x=tone()
        y=live.punch(np.ones_like(x),np.zeros_like(x[:4000]),1000,16000)
        np.testing.assert_allclose(y[1000:1288,0],np.cos(np.linspace(0,np.pi/2,288)))
        self.assertEqual(y[4999,0],1)
        f=io.BytesIO()
        sf.write(f,x,16000,format="FLAC")
        self.assertEqual(live.decode(f.getvalue(),8000).shape,(16000,2))
        with self.assertRaises(ValueError):
            live.decode(b"RIFFbad",16000)
        ref=np.zeros_like(x)
        ref[8000:8100]=.6
        aligned,offset=live.align(np.roll(ref,960,axis=0),ref,16000,auto=True)
        self.assertEqual(offset,60)
        self.assertGreater(aligned[8000,0],.55)

    def test_three_takes_punch_hot_and_tune_routes(self):
        with TemporaryDirectory() as root,TestClient(create_app(projects_dir=Path(root)/"projects")) as api:
            p=api.post("/api/wish",json=dict(wish_text="下雨",generate_variants=False,form_preset="sketch_45s")).json()["project"]
            path="/api/projects/"+p["project_id"]
            api.patch(path+"/blueprint",json=dict(sections=[fixture().sections[0].to_dict()])).raise_for_status()
            p=api.post(path+"/render",json={"sample_rate":16000}).json()["project"]
            for k in range(5):
                res=api.post(path+"/takes",params=dict(section="v",revision=p["revision"],take=1 if k==4 else 0),
                             content=live.wav(tone(hz=400+k*15),16000))
                self.assertEqual(res.status_code,200,res.text[:200])
                p=res.json()["project"]
                c=p["render_manifests"]["audio"]
                self.assertEqual(c["takes"]["vocal:v"],min(3,k+1))
            data=api.get(path+"/vocal-pitch").json()
            self.assertAlmostEqual(data["blobs"][0]["center"],68,delta=.15)
            res=api.post(path+"/vocal-tune",json=dict(blob=0,target=69,revision=p["revision"]))
            self.assertEqual(res.status_code,200,res.text[:200])
            self.assertIn("G5_acoustic_clarity",res.json()["qa_report"]["gates"])
            self.assertAlmostEqual(api.get(path+"/vocal-pitch").json()["blobs"][0]["center"],69,delta=.2)
            self.assertEqual(api.post(path+"/vocal-tune",json=dict(revision=p["revision"])).status_code,409)
            self.assertEqual(api.post(path+"/cover",content=b"fake").status_code,400)
            result=api.post(path+"/export",json=dict(sample_rate=16000)).json()["export_result"]
            cert=json.loads(Path(result["provenance_json"]).read_text(encoding="utf8"))
            self.assertIn("beat_grid_storyboard.json",cert["files_sha256"])

    def test_natural_and_blob_formant_lock(self):
        x=tone()
        bp=fixture()
        np.testing.assert_array_equal(x,pitch_tuner.tune(x,16000,bp,0))
        for strength,target in ((.5,68.5),(1,69)):
            y=pitch_tuner.tune(x,16000,bp,strength)
            b=pitch_tuner.analyze(y,16000,bp)[0]
            self.assertAlmostEqual(b["center"],target,delta=.18)
            self.assertGreater(np.std([p for _,p in b["curve"]]),.02)
            np.testing.assert_array_equal(x[13600:],y[13600:])
        with patch.object(pitch_tuner,"formant_lock",wraps=pitch_tuner.formant_lock) as lock:
            pitch_tuner.tune(x,16000,bp,1,blob=0,target=70)
            lock.assert_called_once()

    def test_openvoice_only_real_pcm(self):
        router=AudioEngineRouter()
        voice="voice_"+"a"*32
        x=tone()
        def invoke(spec,payload,path,**kw):
            self.assertTrue(payload["return_dry"])
            data=base64.b64decode(payload["guide_audio_base64"])
            np.testing.assert_allclose(live.decode(data,16000),x,atol=1e-6)
            path.write_bytes(data)
            return {"worker_meta":{"target_speaker":voice,"dry_vocal":True}}
        with TemporaryDirectory() as root,patch.object(router.gpu_adapter,"probe_health"),patch.object(
                router.gpu_adapter,"invoke_render",side_effect=invoke):
            y,_=router.convert_recording(fixture(),x,16000,voice,False,Path(root))
            np.testing.assert_allclose(x,y,atol=1e-6)

    def test_grid_precision_and_peaks(self):
        bp=fixture()
        bp.time_sig="6/8"
        bp.bpm=137
        bp.sections[0].bars=100
        grid=storyboard(bp)
        self.assertEqual(grid["beats"][-1]["ms"],round(599*30000/137))
        self.assertEqual(grid["beats"][3]["accent"],"secondary")
        x=np.zeros((16000,2))
        x[8000]=1
        self.assertEqual(impacts(live.wav(x,16000)),[500])

    def test_safe_character_projection(self):
        data=dict(characters=[dict(name_zh="早川",palette_hex={"hair":"#112244"},
                    locked_ref_image="../key.png",api_key="secret")],signature_props=[{"name":"罗经"}])
        c=profiles(json.dumps(data).encode())[0]
        self.assertIsNone(c["locked_ref_image"])
        self.assertIn("罗经",c["seed"])
        self.assertNotIn("secret",str(c))
        with self.assertRaises(ValueError):
            profiles(b"["*10)
        with self.assertRaises(ValueError):
            checked_png(b"\x89PNG\r\n\x1a\n")
        def chunk(kind,data):
            return struct.pack(">I",len(data))+kind+data+struct.pack(">I",zlib.crc32(kind+data))
        head=b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",1,1,8,2,0,0,0))
        end=chunk(b"IEND",b"")
        png=head+chunk(b"IDAT",zlib.compress(bytes(4)))+end
        self.assertEqual(checked_png(png),png)
        with self.assertRaises(ValueError):
            checked_png(head+chunk(b"IDAT",b"bad compressed data")+end)

    def test_media_api_boundaries_and_jobs(self):
        with TemporaryDirectory() as root,TestClient(create_app(projects_dir=Path(root)/"projects")) as api:
            url="/api/wish/import-character-dna"
            self.assertEqual(api.post(url,content=b"{}"*140000).status_code,413)
            self.assertEqual(api.post(url,content=b"bad").status_code,400)
            res=api.post(url,json={"name":"An","palette_hex":["#0a2255"],"token":"secret"})
            self.assertNotIn("secret",res.text)
            self.assertEqual(api.post(url,json={"name":"An"},headers={"Origin":"https://wrong.invalid"}).status_code,403)
            profile=res.json()["characters"][0]
            p=api.post("/api/wish",json={"wish_text":"旧书","character_profile":profile,"generate_variants":False,
                                         "form_preset":"sketch_45s"}).json()["project"]
            self.assertEqual(p["blueprint"]["provenance"]["character_profile"]["colors"],["#0a2255"])
            path="/api/projects/"+p["project_id"]
            self.assertEqual(api.get(path+"/mv").status_code,409)
            self.assertEqual(api.post(path+"/jobs/album",json={"ids":[p["project_id"]]*2,
                "title":"音","producer":"A"}).status_code,400)
            self.assertEqual(api.post(path+"/jobs/mv",json={"revision":1,"template":"art;exit"}).status_code,422)

    def test_album_crossfade_cue_provenance(self):
        with TemporaryDirectory() as root:
            tracks=[dict(title="旧书"+str(i),energy=.6,credential={},id=str(i),
                    load=lambda i=i:live.wav(tone(level=.08+.12*i),16000)) for i in range(2)]
            name=album.build_album(Path(root),tracks,"风","小李",crossfade=.5)
            with zipfile.ZipFile(Path(root)/"_albums"/name/"album.zip") as z:
                cert=json.loads(z.read("ALBUM_PROVENANCE.json"))
                self.assertEqual(cert["signature_sha256"],album.signature(cert))
                for key,digest in cert["files_sha256"].items():
                    self.assertEqual(hashlib.sha256(z.read(key)).hexdigest(),digest)
                for row in cert["tracks"]:
                    x,sr=sf.read(io.BytesIO(z.read(row["file"])))
                    self.assertAlmostEqual(measure_integrated_lufs(x,sr),-14,delta=.1)
                x,sr=sf.read(io.BytesIO(z.read("album_continuous.wav")))
                self.assertEqual(len(x),round(3.5*sr))
                self.assertLessEqual(true_peak_4x(x),10**(-1/20))
                self.assertIn("INDEX 01 00:01:37",z.read("album.cue").decode("utf-8-sig"))

    def test_mv_safe_command_and_karaoke(self):
        grid=storyboard(fixture())
        grid["title"]="{\\pos(3,4)}\nattack\U0001f600"
        args=mv.command("Program Files/ffmpeg","libx264","art",True,True,4)
        self.assertNotIn("attack"," ".join(args))
        self.assertIn("3840x2160"," ".join(args))
        self.assertIn("alac",args)
        s=mv.captions(grid,"vinyl",True)
        self.assertNotIn("\\pos(3,4)",s)
        self.assertNotIn("\U0001f600",s)
        self.assertIn("\\kf",s)
        with self.assertRaises(ValueError):
            mv.command("ffmpeg","-evil","art",False,True,4)

    def test_mv_canvas_frames(self):
        js=r"""
global.window={};require('./frontend/mv_exporter.js');
const seen=[],ctx=new Proxy({canvas:{width:1920,height:1080},createRadialGradient:gradient,
createLinearGradient:gradient,measureText:s=>({width:s.length*28}),fillText:s=>seen.push(s)},
{get:(o,k)=>o[k]??(()=>{})});
function gradient(){return {addColorStop(){}}}
const grid={title:'A\u{1f600}',key:'F',bpm:93,bars:[],words:[{lang:'zh',text:'词',start_ms:0,end_ms:900}]};
for(const type of ['portrait','vinyl','art'])window.MuseMV.draw(ctx,{grid,rows:window.MuseMV.lines(grid),
buffer:{sampleRate:16000,getChannelData:()=>new Float32Array(16000)},color:'#456',cover:{width:200,height:100}},12,type,true);
if(seen.includes(grid.title)||!seen.includes('词'))process.exit(1);
require('./frontend/performance.js');
global.Option=function(l,v){this.label=l;this.value=v;};
let calls=0;
const els={'pitch-mode':{value:'pitch'},'live-track':{replaceChildren(){},value:'vocal'},
  'live-range':{replaceChildren(){},value:''},'pitch-canvas':{width:0,getContext:()=>({})},'pitch-note':{textContent:''}};
const proj={project_id:'mw_t',revision:1,active_variant:'A',render_manifests:{audio:{}},
  blueprint:{tracks_mix:[{name:'vocal'}],sections:[{id:'v',label:'主歌'}]}};
window.MusePerformance.bind({byId:k=>els[k]||null,state:{currentProject:proj,activeSectionId:'v'},
  apiRequest:async()=>{calls++;return {blobs:[]};},showToast(){}});
window.MusePerformance.sync();
if(calls!==0||els['pitch-note'].textContent!=='请先渲染当前工程')process.exit(1);
"""
        subprocess.run([shutil.which("node"),"-e",js],check=True,cwd=Path(__file__).resolve().parents[1])
