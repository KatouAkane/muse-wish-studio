"""Offline acoustic regression fixtures for Phase A."""
import base64
import hashlib
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

from backend.app import create_app
from studio_core.audio.engine_router import LocalGPUModelAdapter, AudioEngineRouter
from studio_core.audio.offline_synth import render_blueprint_stems_and_master
from studio_core.audio.sample_engine import SampleEngine, parse_sfz, choke, transpose
from studio_core.audio.studio_fx import pocket_eq
from studio_core.audio.vocal_articulation import contour, formant_lock, estimate_pitch
from studio_core.audio_qa_gate import evaluate_g5
from studio_core.comping_groove import comping_events
from studio_core.models import LyricToken, SectionSpec, WishBlueprint
from studio_core.wish_composer import compose_wish_blueprint
from studio_core.live_director import apply_director_action
from tests.parallel_suite import load_tests


class PhaseA(unittest.TestCase):
    def test_bank_choke_sequence_loop(self):
        bank = SampleEngine()
        a, r = bank.play("tight_rock_kit",42,84,44100)
        b, _ = bank.play("tight_rock_kit",42,84,44100)
        self.assertFalse(np.array_equal(a,b))
        tail, op = bank.play("tight_rock_kit",46,84,44100)
        choke([(3,tail,op["off_by"])],r["group"],203,44100)
        self.assertFalse(np.any(tail[560:]))
        self.assertTrue(np.any(tail[:200]))
        with self.assertRaises(ValueError):
            parse_sfz("<region> sample=../outside.wav")
        layer = parse_sfz("<group> lovel=32 hivel=81 pitch_keycenter=C4 loop_mode=loop_continuous "
                          "loop_start=21 loop_end=188 <region> sample=my piano.wav")[0]
        self.assertEqual((layer["lovel"],layer["hivel"],layer["pitch_keycenter"]),(32,81,60))
        y = transpose(np.sin(np.arange(256)*.09),1.04,1024,layer)
        self.assertGreater(np.std(y[500:]),.3)
        self.assertLess(np.max(abs(np.diff(y))),.2)

    def test_delayed_vibrato_and_cepstrum(self):
        sr = 16000
        t = np.arange(sr)/sr
        tok = LyricToken("a", midi_pitch=69, vibrato_depth=.7)
        f = contour(tok,t,1)
        self.assertTrue(np.all(f[:5600]==440))
        self.assertGreater(f[8500:].std(),7)
        # A low glottal source with a dominant 900 Hz tract resonance.
        x = sum(np.sin(2*np.pi*150*k*t)*(.12/k+np.exp(-((150*k-900)/175)**2)) for k in range(1,25))
        y = formant_lock(x,np.full(sr,225.),sr)
        self.assertAlmostEqual(estimate_pitch(y[3000:5000],sr),225,delta=3)
        self.assertLess(abs(np.argmax(abs(np.fft.rfft(y)))-900),150)

    def test_g5_pitch_mask_and_pop(self):
        sr = 16000
        bp = WishBlueprint("Song","",bpm=60,sections=[SectionSpec("v","Verse","v",
            lyric_tokens=[LyricToken("a",midi_pitch=69)])])
        t = np.arange(sr)/sr
        y = .1*np.sin(2*np.pi*440*t)+.04*np.sin(2*np.pi*1760*t)
        self.assertTrue(evaluate_g5(bp,y,sr,y)["passed"])
        self.assertFalse(evaluate_g5(bp,y,sr,np.sin(2*np.pi*330*t))["passed"])
        # ACE-Step diffusion vocal improvising an in-key fifth (G4=392Hz in C Major vs scored A4=440Hz) passes G5,
        # whereas an out-of-key accidental (F#4=370Hz in C Major, 100 cents off nearest scale tone) fails G5.
        g4_in_key = .1*np.sin(2*np.pi*392.0*t)+.04*np.sin(2*np.pi*1568.0*t)
        fs4_out_key = .1*np.sin(2*np.pi*369.99*t)+.04*np.sin(2*np.pi*1479.98*t)
        self.assertTrue(evaluate_g5(bp,g4_in_key,sr,g4_in_key,engine_mode="ace_step_1_5")["passed"])
        self.assertFalse(evaluate_g5(bp,fs4_out_key,sr,fs4_out_key,engine_mode="ace_step_1_5")["passed"])
        self.assertFalse(evaluate_g5(bp,y,sr,np.zeros(sr))["passed"])
        self.assertFalse(evaluate_g5(bp,y,sr,y,dict(vocal=y*.001,chords=y))["passed"])
        pop = np.zeros((sr,2))
        pop[4096,0] = .98
        self.assertFalse(evaluate_g5(bp,pop,sr)["passed"])

    def test_groove_and_choir(self):
        for meter in ("3/4","6/8","4/4"):
            bp = compose_wish_blueprint("收据",genre_pack_id="citypop_1984",form_preset="sketch_45s",time_sig=meter)
            bp,_ = apply_director_action(bp,dict(action="performance",instruction="副歌扫弦 假音"))
            chorus = next(s for s in bp.sections if s.kind=="Chorus")
            bp.sections = [chorus]
            self.assertEqual(chorus.comping_style,"guitar_strum")
            self.assertTrue(all(t.technique=="falsetto" for t in chorus.lyric_tokens))
            notes = list(comping_events(chorus,bp,"warm_piano"))
            self.assertEqual(notes,list(comping_events(chorus,bp,"warm_piano")))
            self.assertGreater(len(notes),chorus.bars*4)
            self.assertLessEqual(max(n["beat"]+n["duration"] for n in notes),chorus.bars*bp.beats_per_bar())
        result = render_blueprint_stems_and_master(bp,8000)
        for name in ("vocal","vocal_double","harmony"):
            self.assertTrue(np.any(result["stems"][name]))

    def test_pocket(self):
        sr = 16000
        x = np.sin(2*np.pi*1900*np.arange(sr)/sr)[:,None]
        y = pocket_eq(x,sr,np.r_[np.ones(sr//2),np.zeros(sr//2)],.7)
        self.assertLess(y[:sr//2].std(),.8*x.std())
        np.testing.assert_array_equal(y[sr//2:],x[sr//2:])

    def test_web_audio_lazy_node(self):
        subprocess.run(["node","-e", """
const vm=require("node:vm"),fs=require("node:fs"),assert=require("node:assert");
let calls=0;
const window={fetch(){calls++;throw Error("offline")}};
vm.runInNewContext(fs.readFileSync("frontend/web_synth.js","utf8"),{window});
const synth=new window.MuseWebSynth();
assert.equal(calls,0);
synth.ctx={decodeAudioData(){}};
synth.warmSamples([]).then(()=>assert.equal(calls,1));
let stopped=false;
synth.sampleNote({hat:{gain:{cancelScheduledValues(){},setTargetAtTime(){stopped=true}}}},"x",0,88,0,0,"chh");
assert(stopped);
"""],check=True,cwd=Path(__file__).resolve().parents[1])

    def test_gpu_dry_survives_remix(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ,{"MUSEWISH_CONTROL_DIR":temp+"/control"}):
            with TestClient(create_app(projects_dir=Path(temp)/"projects")) as api:
                record=api.get("/api/samples/manifest").json()["samples"][0]
                self.assertEqual(hashlib.sha256(api.get("/api/samples/"+record["sample"]).content).hexdigest(),record["sha256"])
                self.assertEqual(api.get("/api/samples/bass/index.json").status_code,404)
                p=api.post("/api/wish",json={"wish_text":"雨伞","generate_variants":False,
                           "form_preset":"sketch_45s"}).json()["project"]
                path="/api/projects/"+p["project_id"]
                sec=SectionSpec("v","Verse","v",bars=1,lyrics_lines=["啊"],lyric_tokens=[LyricToken("啊",midi_pitch=69)])
                api.put(path+"/blueprint",json={"sections":[sec.to_dict()],"bpm":120}).raise_for_status()

                def generate(spec,payload,target,**kwargs):
                    self.assertTrue(payload["return_dry"])
                    x=.1*np.sin(2*np.pi*220*np.arange(88200)/44100)
                    sf.write(target,np.column_stack((x,x)),44100)
                    return dict(worker_meta={"dry_vocal":True},audio_info={})

                opts=dict(engine_mode="openvoice_v2",fallback_to_whitebox=False)
                with patch.object(LocalGPUModelAdapter,"probe_health",return_value={"online":True}), \
                     patch.object(LocalGPUModelAdapter,"invoke_render",side_effect=generate) as worker:
                    first=api.post(path+"/render",json=opts).json()["render_result"]
                    dry=Path(first["master_wav"]).parent/"dry"
                    self.assertEqual(hashlib.sha256((dry/"index.json").read_bytes()).hexdigest(),first["dry_digest"])
                    self.assertEqual(sf.info(dry/"vocal.wav").channels,2)
                    api.patch(path+"/tracks/vocal",json={"gain_db":-6,"comp_amount":.5}).raise_for_status()
                    response=api.post(path+"/render",json=opts)
                    response.raise_for_status()
                    changed=response.json()["render_result"]
                    self.assertLess(changed["dsp_qa_seconds"],.5)
                    comparison=response.json()["artifact_urls"]["master_compare_wav"]
                    self.assertEqual(api.get(comparison).content,Path(first["master_wav"]).read_bytes())
                    self.assertEqual(api.get(comparison.replace("master.wav","dry/vocal.wav")).status_code,404)
                    self.assertTrue(changed["remixed"])
                    self.assertEqual(first["dry_digest"],changed["dry_digest"])
                    self.assertEqual(worker.call_count,1)
                    self.assertEqual(changed["engine"],"openvoice_v2")
                    p=api.get(path).json()["project"]
                    tracks = p["blueprint"]["tracks_mix"]
                    tracks[0]["pan"] = -.3
                    saved=api.put(path+"/blueprint",json={"tracks_mix":tracks}).json()["project"]
                    opt={**opts,"remix_revision":saved["revision"]}
                    fresh=api.post(path+"/render",json=opt)
                    fresh.raise_for_status()
                    self.assertEqual(fresh.json()["render_result"]["dry_digest"],first["dry_digest"])
                    self.assertEqual(api.post(path+"/render",json=opt).status_code,409)
                    self.assertEqual(worker.call_count,1)
                    # A fresh Core 1 draft without a mix change must be a real rebuild.
                    draft=api.post(path+"/render",json={"engine_mode":"symbolic_whitebox"}).json()["render_result"]
                    self.assertFalse(draft["remixed"])
                    self.assertNotEqual(draft["dry_digest"],first["dry_digest"])

    def test_ace_split_and_original(self):
        bp = compose_wish_blueprint("雨伞",genre_pack_id="citypop_1984",form_preset="sketch_45s")
        bp.sections = [SectionSpec("v","Verse","v",bars=1)]
        router = AudioEngineRouter()
        rate = 44100
        t = np.arange(round(rate*bp.duration_seconds()))/rate
        parts = {}
        for i, name in enumerate(("vocals","drums","bass","other"),1):
            buf = io.BytesIO()
            y = .1*np.sin(2*np.pi*110*i*t)
            sf.write(buf,np.column_stack((y,y)),rate,format="WAV")
            parts[name] = base64.b64encode(buf.getvalue()).decode()

        def worker(spec,payload,target,**kwargs):
            target.write_bytes(base64.b64decode(parts["vocals"]))
            meta = dict(separated_audio=parts) if payload["auto_split_stems"] else {}
            return dict(worker_meta=meta,audio_info=dict(sample_rate=rate,duration_sec=bp.duration_seconds()))

        with tempfile.TemporaryDirectory() as temp, \
             patch.object(LocalGPUModelAdapter,"probe_health",return_value={"online":True}), \
             patch.object(LocalGPUModelAdapter,"invoke_render",side_effect=worker):
            split = router.render_project_audio(bp,Path(temp)/"split","ace_step_1_5",fallback_to_whitebox=False)
            self.assertTrue(split["stems_split"])
            self.assertTrue(split["dry_digest"])
            for i,name in enumerate(("vocal","drums","bass","chords"),1):
                x,sr=sf.read(Path(temp)/"split/dry"/(name+".wav"))
                self.assertAlmostEqual(estimate_pitch(x[1000:5000,0],sr),110*i,delta=2)
            raw = router.render_project_audio(bp,Path(temp)/"original","ace_step_1_5",
                                              fallback_to_whitebox=False,auto_split_stems=False)
            self.assertFalse(raw["stems_split"])
            self.assertIsNone(raw["dry_digest"])
            self.assertEqual(Path(raw["master_wav"]).read_bytes(),base64.b64decode(parts["vocals"]))
