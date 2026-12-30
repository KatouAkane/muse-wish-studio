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

    def test_phrase_preview_is_read_only_and_matches_committed_dry_window(self):
        from studio_core.audio.offline_synth import encode_stereo_wav
        from backend.project_store import RevisionConflictError

        with TemporaryDirectory() as root, TestClient(create_app(projects_dir=Path(root)/"projects")) as api:
            store = api.app.state.store
            made = api.post("/api/wish", json=dict(wish_text="下雨", generate_variants=False,
                                                   form_preset="sketch_45s", time_sig="4/4")).raise_for_status().json()
            pid = made["project"]["project_id"]
            path = "/api/projects/" + pid
            sec = fixture().sections[0]
            sec.lyrics_lines = ["雨风", "夜"]
            sec.lyric_tokens = [LyricToken(t, beat_start=a, duration_beats=n, midi_pitch=69)
                                for t, a, n in [("雨", .2, .7), ("风", 1., .6), ("夜", 2.2, .6)]]
            api.patch(path+"/blueprint", json=dict(sections=[sec.to_dict()], bpm=120,
                                                   language_mode="zh", vocal_gender="female")).raise_for_status()
            api.post(path+"/render", json=dict(sample_rate=16000, engine_mode="symbolic_whitebox",
                                               prefer_edge_tts=False)).raise_for_status()
            project_root = store.projects_dir/pid

            def disk():
                return {f.relative_to(project_root).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest()
                        if f.is_file() else None for f in project_root.rglob("*")}

            def preview_commit(route, preview_kw, commit_kw):
                p = store.load_project(pid)
                state = disk()
                old = p.render_manifests["audio"]
                x, _ = live.read_dry(project_root/old["generation_dir"], old, "vocal")
                with (patch.object(store, "prepared_stage", side_effect=AssertionError("preview wrote stage")),
                      patch("backend.phase_d.safe_write_bytes_atomic", side_effect=AssertionError("preview staged input")),
                      patch.object(live, "wav", side_effect=AssertionError("preview created a retained take"))):
                    res = api.post(path+route+"-preview", **preview_kw).raise_for_status()
                    repeat = api.post(path+route+"-preview", **preview_kw).raise_for_status()
                self.assertEqual(res.headers.get("cache-control"), "no-store")
                self.assertEqual(res.headers["content-type"], "audio/wav")
                self.assertEqual((res.headers["x-revision"], res.headers["x-start-frame"],
                                  res.headers["x-end-frame"]), (str(p.revision), "1600", "12800"))
                self.assertEqual(len(res.content), 44 + 4*(12800-1600))
                self.assertEqual(repeat.content, res.content)
                self.assertNotEqual(res.content, encode_stereo_wav(x[1600:12800], 16000))
                self.assertEqual(state, disk())
                unchanged = store.load_project(pid)
                self.assertEqual(unchanged.revision, p.revision)
                self.assertEqual(unchanged.qa_report, p.qa_report)
                self.assertEqual(unchanged.render_manifests, p.render_manifests)
                api.post(path+route, **commit_kw).raise_for_status()
                new = store.load_project(pid)
                self.assertEqual(new.revision, p.revision+1)
                c = new.render_manifests["audio"]
                self.assertNotEqual(c["generation_id"], old["generation_id"])
                committed, _ = live.read_dry(project_root/c["generation_dir"], c, "vocal")
                self.assertEqual(res.content, encode_stereo_wav(committed[1600:12800], 16000))

            q = dict(revision=store.load_project(pid).revision, section="v", gate=-80)
            wave = live.wav(tone(hz=415.3), 16000)
            preview_commit("/takes", dict(params={**q, "anchor": 1}, content=wave), dict(params=q, content=wave))
            q = dict(revision=store.load_project(pid).revision, section="v", blob=1, target=69, strength=1.0)
            self.assertTrue(any(x["id"] == 1 for x in api.get(path+"/vocal-pitch").json()["blobs"]))
            preview_commit("/vocal-tune", dict(json=q), dict(json=q))
            state = disk()
            url = path+"/vocal-tune-preview"
            self.assertEqual(api.post(url, json=q).status_code, 409)
            p = store.load_project(pid)
            q["revision"] = p.revision
            for invalid in ({"section": ""}, {"blob": 999}, {"blob": True}, {"target": 101}, {"apply": True}):
                self.assertEqual(api.post(url, json={**q, **invalid}).status_code, 422)
            self.assertEqual(api.post(url, json=q, headers={"Origin": "https://invalid.example"}).status_code, 403)
            self.assertEqual(api.post(url, content=b" "*1025, headers={"Content-Type": "application/json"}).status_code, 413)
            # A change between validation of the owner and delivery must suppress the reply.
            raced = RevisionConflictError(pid, p.revision, p.revision+1)
            with patch.object(store, "stable_audio_snapshot", side_effect=[store.stable_audio_snapshot(p), raced]):
                self.assertEqual(api.post(url, json=q).status_code, 409)
            params = dict(revision=p.revision, section="v", anchor=1)
            url = path+"/takes-preview"
            for invalid in ({"track": "bass"}, {"take": 1}, {"anchor": -1}):
                self.assertEqual(api.post(url, params={**params, **invalid}, content=wave).status_code, 422)
            self.assertEqual(api.post(url, params=params, content=b"RIFFbad").status_code, 400)
            self.assertEqual(api.post(url, params=params, content=live.wav(np.zeros((31*8000, 2)), 8000)).status_code, 400)
            self.assertEqual(api.post(url, params=params, content=b"!"*((16 << 20)+1)).status_code, 413)
            self.assertEqual(state, disk())

    def test_phrase_controls_require_click_and_release_stale_audio(self):
        script = r"""
const assert=require('node:assert/strict');
let subscribe, pagehide, release, dirty=false, played=0, revoked=0;
const calls=[], notices=[], els={};
const make=(id,value='')=>els[id]={value,hidden:false,handlers:{},replaceChildren(){},
  addEventListener(event,fn){this.handlers[event]=fn;}};
for(const id of ['live-track','live-range','pitch-note','pitch-player','pitch-canvas','pitch-phrase',
  'pitch-phrase-player','pitch-phrase-file','pitch-phrase-status','pitch-phrase-blob','pitch-phrase-target',
  'pitch-phrase-tune','pitch-phrase-take','live-align'])make(id);
make('pitch-mode','pitch');make('pitch-strength','65');make('live-gate','-60');make('live-shift','30');
const player=els['pitch-phrase-player'], panel=els['pitch-phrase'];
Object.assign(player,{pause(){},load(){},removeAttribute(k){delete this[k]},async play(){played++}});
els['pitch-canvas'].getContext=()=>null;
global.Option=function(label,value){this.value=value;};
global.window={location:{hostname:'localhost',protocol:'http:'},__museStore:{subscribe:fn=>{subscribe=fn}},
  addEventListener(event,fn){if(event==='pagehide')pagehide=fn}};
URL.createObjectURL=()=> 'blob:local';URL.revokeObjectURL=url=>{assert.equal(url,'blob:local');revoked++};
const answer=()=>({ok:true,headers:{get:k=>({'content-type':'audio/wav','content-length':'364',
  'x-revision':'4','x-start-frame':'160','x-end-frame':'240'})[k]},body:{cancel(){}},blob:async()=>({size:364})});
global.fetch=async(path,init)=>{calls.push({path,init});return calls.length===1?answer():new Promise(r=>release=r)};
const p={project_id:'mw_t',revision:4,active_variant:'A',render_manifests:{audio:{generation_id:'gen_test',
  active_variant:'A',engine_mode:'symbolic_whitebox',dry_digest:'synthetic'}},blueprint:{bpm:120,time_sig:'4/4',
  tracks_mix:[{name:'vocal'}],sections:[{id:'v',bars:2,label:'主歌'}],vocal_gender:'female'}};
const state={currentProject:p,activeSectionId:'v',activeTab:'pianoroll',artifactUrls:{master_wav:'/master.wav'}};
require('./frontend/performance.js');
window.MusePerformance.bind({byId:k=>els[k]||null,state,stopPlayback(){},showToast:m=>notices.push(m),
  getPendingSaveState:()=>({dirty}),apiRequest:async path=>{assert.match(path,/vocal-pitch/);
    return {revision:4,blobs:[{id:2,line:0,pitch:70,center:69,text:'雨',section:'v'}]}}});
const click=(mode,isTrusted=true)=>els['pitch-phrase-'+mode].handlers.click({isTrusted});
(async()=>{
  window.MusePerformance.sync();await new Promise(r=>setImmediate(r));panel.open=true;
  assert.equal(panel.hidden,false);assert.equal(els['pitch-phrase-blob'].value,'2');
  const file={size:500};els['pitch-phrase-file'].files=[file];await els['pitch-phrase-file'].handlers.change({});
  await click('take',false);await click('tune',false);assert.equal(calls.length,0);
  await click('tune');assert.equal(calls.length,1);assert.equal(played,1);
  assert.equal(calls[0].path,'/api/projects/mw_t/vocal-tune-preview');
  assert.deepEqual(JSON.parse(calls[0].init.body),{revision:4,section:'v',blob:2,target:70,strength:.65});
  assert.equal(calls[0].init.mode,'same-origin');assert.equal(calls[0].init.cache,'no-store');
  assert.equal(calls[0].init.redirect,'error');assert.equal(player.src,'blob:local');
  const late=click('take');assert.equal(revoked,1);assert.equal(calls.length,2);
  const request=calls[1];assert.match(request.path,/takes-preview[?]/);assert.equal(request.init.body,file);
  const query=new URLSearchParams(request.path.split('?')[1]);
  assert.equal(query.get('anchor'),'2');assert.equal(query.get('offset'),'30');
  state.activeSectionId='elsewhere';subscribe(null,'section');assert.equal(request.init.signal.aborted,true);
  release(answer());await late;assert.equal(played,1);assert.equal(player.hidden,true);assert.equal(panel.hidden,true);
  assert.equal(notices.length,0);state.activeSectionId='v';dirty=true;await click('tune');
  assert.equal(calls.length,2);assert.equal(notices.length,1);pagehide();assert.equal(revoked,1);
})().catch(error=>{console.error(error);process.exitCode=1;});
"""
        subprocess.run([shutil.which("node"), "-e", script], check=True, cwd=Path(__file__).resolve().parents[1])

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

    def test_retune_declick_only_removes_new_isolated_residual(self):
        sr, notch = 16000, 1720
        original = tone(sr)[:4096].copy()
        original[730] += [0.62, 0.58]  # An intentional transient in both recorded channels.
        saved = original.copy()
        base = (0.012*np.sin(np.arange(len(original))*0.048))[:,None]
        guard = pitch_tuner._preserve_source_through_steps
        self.assertIs(guard(original, base, sr), base)
        damaged = base.copy()
        damaged[notch:notch+2,0] = [.8, -.84]
        fixed = guard(original, damaged, sr)
        np.testing.assert_array_equal(original, saved)
        np.testing.assert_array_equal(fixed[notch:notch+2], np.zeros((2, 1)))
        fade = round(.0012*sr)
        np.testing.assert_array_equal(fixed[:notch-fade-2], base[:notch-fade-2])
        np.testing.assert_array_equal(fixed[notch+fade+3:], base[notch+fade+3:])
        made, reference = original + fixed, original + base
        np.testing.assert_array_equal(made[728:733], reference[728:733])
        self.assertLess(np.abs(np.diff(made[notch-3:notch+5], axis=0)).max(), .09)
        self.assertGreater(np.abs(np.diff(reference[728:733], axis=0)).max(), .5)

    def test_scored_retune_keeps_pitch_and_note_edges_through_local_recovery(self):
        voiced = tone()
        bp = fixture()
        first, last = 1600, 13600
        for target in (67, 69):
            ordinary = pitch_tuner.tune(voiced, 16000, bp, 1, blob=0, target=target)
            self.assertAlmostEqual(pitch_tuner.analyze(ordinary, 16000, bp)[0]["center"], target, delta=.24)
            np.testing.assert_array_equal(ordinary[:first], voiced[:first])
            np.testing.assert_array_equal(ordinary[last:], voiced[last:])
        clean_up = ordinary
        synth = pitch_tuner.formant_lock
        def with_pop(samples, targets, sr):
            result = synth(samples, targets, sr)
            center = len(result)//2
            result[center:center+2] = [-.88, .90]
            return result
        with patch.object(pitch_tuner, "formant_lock", side_effect=with_pop):
            repaired = pitch_tuner.tune(voiced, 16000, bp, 1, blob=0, target=69)
        center = (first+last)//2
        np.testing.assert_array_equal(repaired[center:center+2], voiced[center:center+2])
        np.testing.assert_array_equal(repaired[:center-48], clean_up[:center-48])
        np.testing.assert_array_equal(repaired[center+48:], clean_up[center+48:])
        self.assertAlmostEqual(pitch_tuner.analyze(repaired, 16000, bp)[0]["center"], 69, delta=.24)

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
