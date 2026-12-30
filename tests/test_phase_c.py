"""Phase C contracts. All project and adapter fixtures are disposable."""
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import unittest
import subprocess
from unittest.mock import patch, AsyncMock

import numpy as np
from fastapi.testclient import TestClient

from backend.app import create_app
from scripts.gpu_worker_server import Core2RenderRequest
from studio_core.audio import sample_engine
from studio_core.audio.automation import effects
from studio_core.audio.mix_math import automate_fader, sum_channels
from studio_core.audio.remix import _effects
from studio_core.audio.engine_router import checkpoints
from studio_core.audio_qa_gate import evaluate_g3_harmonic_alignment, evaluate_g4_prosody_and_lyrics
from studio_core.live_director import apply_director_action
from studio_core.lora import scan_loras, snapshot
from studio_core.lyric_style_linter import lint_lyrics_lines
from studio_core.models import WishBlueprint
from studio_core.motif_composer import colors
from studio_core.rhyme_lexicon import candidates, family, ZH
from studio_core.wish_composer import compose_wish_blueprint


def sketch(**kw):
    return compose_wish_blueprint("夏夜便利店的汽水", form_preset="sketch_45s", **kw)


class PhaseC(unittest.TestCase):
    def test_local_scene_and_multilingual_guards(self):
        for lang in ("zh","ja","en","zh_en","ja_en"):
            bp = sketch(language_mode=lang)
            self.assertTrue(evaluate_g3_harmonic_alignment(bp)["passed"])
            self.assertGreaterEqual(evaluate_g4_prosody_and_lyrics(bp)["prosody_score"],90)
            self.assertEqual(bp.provenance["lyrics_source"],"local_playwright")
        bp = compose_wish_blueprint("夏夜便利店的汽水")
        verses = [s.lyrics_lines for s in bp.sections if s.kind=="Verse"]
        self.assertIn("便利店",verses[0][0])
        self.assertNotEqual(verses[0],verses[1])
        self.assertNotEqual(sketch().sections[1].lyrics_lines,
                            compose_wish_blueprint("车站",form_preset="sketch_45s").sections[1].lyrics_lines)

    def test_byok_opt_in_and_fallback(self):
        with patch("studio_core.providers.OpenAICompatLLMProvider") as cls:
            call = cls.return_value.complete_structured = AsyncMock(return_value={})
            sketch()
            call.assert_not_called()
            bp = sketch(use_byok_playwright=True)
            self.assertEqual(call.await_count,2)
            self.assertEqual(bp.provenance["lyrics_source"],"local_playwright")
            script = {s.id:dict(lyrics=s.lyrics_lines,chords=["G13"]) for s in bp.sections if s.lyrics_lines}
            call.return_value = script
            self.assertEqual(sketch(use_byok_playwright=True).provenance["lyrics_source"],"byok")
            script["verse_1"]["lyrics"][0]="星辰大海"
            self.assertEqual(sketch(use_byok_playwright=True).provenance["lyrics_source"],"local_playwright")

    def test_director_and_rhymes(self):
        original=sketch()
        bp,_=apply_director_action(original,dict(action="playwright",themes={"verse_1":"小卖部"},rhyme="ang",hook=[-2,4,3]))
        self.assertIn("小卖部",bp.sections[1].lyrics_lines[0])
        self.assertNotEqual(bp.sections[2].melody_notes,original.sections[2].melody_notes)
        self.assertTrue(all(family(w,"zh")=="ang" for s in bp.sections for w in s.lyrics_lines))
        self.assertEqual(len(ZH),14)
        from studio_core.rhyme_lexicon import bank
        for key in ZH:
            for length in (1,2):
                self.assertTrue({1,2,3,4}<={v[-1] for v in bank("zh",key).values() if len(v)==length})
        for word,lang in (("光","zh"),("秋","zh"),("あめ","ja"),("train","en")):
            result=candidates(word,lang)
            self.assertTrue(6<=len(result["candidates"])<=12)
            self.assertTrue(all(family(w,lang)==result["rhyme"] for w in result["candidates"]))
            self.assertFalse(lint_lyrics_lines(result["candidates"])["p0_count"])

    def test_compound_lofi_bass(self):
        for meter in ("3/4","6/8"):
            bp = sketch(genre_pack_id="lofi_tape_study", time_sig=meter)
            report = evaluate_g3_harmonic_alignment(bp)
            self.assertEqual(report["bass_support_ratio"],1)
            self.assertTrue(report["passed"])

    def test_motif_and_chord_palette(self):
        _,verse,chorus,_=sketch().sections
        self.assertGreater(np.mean([n["pitch"] for n in chorus.melody_notes]),
                           np.mean([n["pitch"] for n in verse.melody_notes]))
        for symbol in ("G7","C","Am"):
            options=colors(symbol,"C","F","Em")
            self.assertTrue(5<=len(options)<=8)
            self.assertTrue(all(len(c["midi_voicing"])==4 for c in options))
        self.assertIn("G13",[c["symbol"] for c in colors("G7","C")])
        self.assertTrue(any(2 in {p%12 for p in c["midi_voicing"]} for c in colors("C","C") if c["symbol"]=="Cmaj9"))

    def test_seek_and_audio_param_ramps(self):
        subprocess.run(["node","-e", """
const vm=require("node:vm"),fs=require("node:fs"),assert=require("node:assert/strict");
const window={};
vm.runInNewContext(fs.readFileSync("frontend/web_synth.js","utf8"),{window});
const synth=new window.MuseWebSynth();
const param=()=>({calls:[],cancelScheduledValues(t){this.calls.push(t)},
  setValueAtTime(v,t){this.calls.push([v,t])},linearRampToValueAtTime(v,t){this.calls.push([v,t])}});
const a=param(),b=param(),c=param(),d=param();
synth.buses={vocal:{autoGain:{gain:a},autoFilter:{frequency:b},panner:{pan:c},reverbSend:{gain:d}}};
synth.ctx={};
const lane=(x,y)=>[{beat:0,value:x},{beat:8,value:y}];
synth.blueprint={bpm:120,automation_lanes:{vocal:{volume:lane(0,1),filter_cutoff:lane(200,1000),
  pan:lane(-1,1),reverb_send:lane(.2,.6)}}};
synth.scheduleAutomation(4,3);
assert.deepEqual(a.calls,[3,[.5,3],[1,5]]);
assert.deepEqual(b.calls,[3,[600,3],[1000,5]]);
assert.deepEqual(c.calls,[3,[0,3],[1,5]]);
assert.equal(d.calls[1][0],.26);
"""],check=True,cwd=Path(__file__).resolve().parents[1])

    def test_validation_and_loop(self):
        self.assertEqual(WishBlueprint.from_dict({}).automation_lanes,{})
        for values in ([(0,1.51)],[(0,1),(0,0)],[(2,1),(1,0)],[(0,float("nan"))],[(-1,1)]):
            with self.assertRaises(ValueError):
                WishBlueprint.from_dict(dict(automation_lanes={"master":{"volume":[dict(beat=b,value=v) for b,v in values]}}))
        for params in sketch(game_loop_mode=True).automation_lanes.values():
            for points in params.values():
                self.assertEqual(points[0]["value"],points[-1]["value"])

    def test_post_fx_envelopes_hot_bus(self):
        bp=sketch()
        spec=next(t for t in bp.tracks_mix if t.name=="chords")
        before=_effects(spec,bp)
        points=[dict(beat=0,value=0),dict(beat=96,value=1)]
        bp.automation_lanes["chords"].update(volume=points,pan=points)
        self.assertEqual(before,_effects(spec,bp))
        wet=np.ones((44100*54,2))
        wet.flags.writeable=False
        start=perf_counter()
        x=automate_fader(wet,44100,bp,"chords")
        bus=sum_channels(wet,[(x,1.,1.)]+[(wet,.1,.1)]*8)
        elapsed = perf_counter() - start
        print(f"[G3] Existing 54s nine-track hot DSP loop: {elapsed * 1000:.3f} ms (limit 500 ms)", flush=True)
        self.assertLess(elapsed,.5)
        self.assertGreater(bus[-1,1],bus[0,1])
        self.assertEqual(wet[0,0],1)
        bp.automation_lanes["chords"]["reverb_send"]=points
        self.assertNotEqual(before,_effects(spec,bp))
        self.assertTrue(np.isfinite(effects(wet[:4096],44100,bp,"chords")).all())

    def test_bank_and_external_preview(self):
        with TemporaryDirectory() as tmp, patch.object(sample_engine,"USER",Path(tmp)):
            root=Path(tmp)
            (root/"custom.sfz").write_text("<region> sample=key.wav key=60")
            (root/"custom.license").write_text("MIT")
            (root/"key.wav").write_bytes(sample_engine.preview("guzheng",True))
            with TestClient(create_app(projects_dir=root/"projects")) as api:
                packs=api.get("/api/samples/packs").json()["packs"]
                self.assertTrue({"guzheng","erhu_bowed","flute_dizi","rhodes_ep","brass_sax"}<={p["name"] for p in packs})
                self.assertEqual(next(p for p in packs if p["name"]=="custom")["license"],"MIT")
                self.assertEqual(api.get("/api/samples/preview?name=custom&builtin=false").content[:4],b"RIFF")
                self.assertGreaterEqual(len(api.get("/api/prosody/rhymes?word=rain&lang=en").json()["candidates"]),6)
                self.assertEqual(api.get("/styles.css").headers.get("cache-control"),"no-cache")

    def test_lora_name_filter_and_provenance(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            directory=root/"ACE-Step/loras"
            directory.mkdir(parents=True)
            for name in ("a.pt","a.ckpt","a.bin","a.pth","a.pickle","a.pt.safetensors"):
                (directory/name).write_bytes(b"invalid")
                with self.assertRaises(ValueError):
                    Core2RenderRequest(lora_id=name)
                with self.assertRaises(ValueError):
                    snapshot(root,name)
            (directory/"a.safetensors").write_bytes(b"snapshot")
            (directory/"a.license").write_text("MIT")
            self.assertEqual(scan_loras(root)["loras"],["a.safetensors"])
            raw,record=snapshot(root,"a.safetensors")
            self.assertEqual(checkpoints([record])[0]["sha256"],hashlib.sha256(raw).hexdigest())
            for name in ("../x.safetensors","a/b.safetensors","foo.PT","a b.safetensors"):
                with self.assertRaises(ValueError):
                    WishBlueprint.from_dict({"lora_id":name})
