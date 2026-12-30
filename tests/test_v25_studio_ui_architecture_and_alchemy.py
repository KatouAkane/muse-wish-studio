"""Cross-layer contracts. Job, GPU and arrangement matrices live in test_v25_{backend,gpu,composition}."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from tests.parallel_suite import load_tests
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import numpy as np
from scipy import signal

from studio_core.audio.offline_synth import apply_stereo_reverb, _build_reverb_ir_pair, rbj_highpass_sos, true_peak_4x
from studio_core.audio.remix import DryCache, remix_source
from studio_core.export.export_suite import export_project_bundle
from studio_core.export.score import lyrics_lrc, musicxml
from studio_core.live_director import apply_director_action
from studio_core.models import LyricToken, SectionSpec, TrackMixSpec, WishBlueprint
from studio_core.safe_fs import directory_session, write_session_file
from studio_core.wish_composer import compose_wish_blueprint

ROOT = Path(__file__).resolve().parents[1]


class StudioContracts(unittest.TestCase):
    def test_responsive_controls_and_local_assets(self):
        html, css, js = ((ROOT / "frontend" / f).read_text(encoding="utf8")
                         for f in ("index.html", "styles.css", "studio.js"))
        # The deferred classic asset is the single runtime entry at its existing URL.
        studio_scripts = re.findall(r'<script\b[^>]*\bsrc="/studio\.js(?:\?[^"]*)?"[^>]*>', html)
        self.assertEqual(len(studio_scripts), 1)
        self.assertRegex(studio_scripts[0], r"\bdefer\b")
        self.assertIn("?v=", studio_scripts[0])
        ids = re.findall(r'\bid="([^"]+)"', html)
        self.assertEqual(len(set(ids)), len(ids))
        for name in ("dock-splitter", "mixer-splitter", "cancel-job", "job-progress", "transport-seek",
                     "roll-track", "roll-zoom", "drum-mode", "btn-theme", "btn-undo", "btn-redo",
                     "btn-duplicate", "btn-rename", "copilot-live-bar", "song-wave"):
            self.assertIn(name, ids)
        extra_js = "".join((ROOT / "frontend" / f).read_text(encoding="utf8")
                           for f in ("mv_exporter.js", "performance.js", "capture.js"))
        self.assertNotRegex(html, r'(?:src|href)="https?://')
        self.assertNotRegex(html + js + extra_js, r'[\U0001f300-\U0001faff]')
        self.assertRegex(css, r"\.daw-shell\s*\{[^}]*display:\s*flex")
        self.assertIn("min-width:720px", css)
        self.assertIn("max-width:1120px", css)
        self.assertRegex(js, r'typeof\s+\w+\.EventSource\s*===\s*"function"')

    def test_node_vm_compound_transport_and_409_replay(self):
        script = r"""
const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict');
const env={document:{addEventListener(){},querySelector(){return null},getElementById(){return null}},
  setInterval(){return 1},clearInterval(){},setTimeout(cb){cb()},console};
env.window=env;
vm.createContext(env);
vm.runInContext(fs.readFileSync('frontend/web_synth.js','utf8'),env);
const synth=new env.MuseWebSynth();
synth.ctx={currentTime:0};
synth.ensureContext=()=>synth.ctx;
synth.applyTracksMix=()=>{};
synth._startAmbience=()=>{};
const hits=[], tones=[];
synth.triggerDrum=(name)=>hits.push(name);
synth.triggerMelodyNote=(pitch,duration)=>tones.push([pitch,duration]);
synth.trackSpecs={flute:{role:'lead_solo'}};
const sec={id:'s',bars:2,locked:false,drum_grid:{kick:[1]},drum_fill_grid:{rim:[1]},has_drum_fill:true,
  track_notes:{flute:[{beat:2,pitch:67,duration:2}]},key_offset_semitones:0};
const bp={time_sig:'6/8',bpm:120,sections:[sec],tracks_mix:[],cover_strength:.5,form_preset:'sketch_45s'};
synth.play(bp,{startBeat:3.125});
assert.equal(synth._totalSteps16,24);
assert.equal(synth._currentStep16,12);
synth._scheduleStep(synth._currentStep16,0,.5);
assert.deepEqual(hits,['rim']);
assert.deepEqual(tones,[[67,.4375]]);
assert.equal(synth._playheadBeat,3.125);
synth.stop();
const bootHandlers = [];
env.document.addEventListener = (type, handler) => { if (type === 'DOMContentLoaded') bootHandlers.push(handler); };
vm.runInContext(fs.readFileSync('frontend/studio.js','utf8'),env);
assert.equal(bootHandlers.length, 1);
const bootCode = Function.prototype.toString.call(bootHandlers[0]);
const bootOrder = [
  /\bbindAllEvents\d*\(/, /\bMusePerformance\b[^;]*\bbind\b/, /\bMuseMV\b[^;]*\bbind\b/,
  /\bsetupXyPadEvents\d*\(/, /\bsetupPianoRollEvents\d*\(/, /\brenderAll\d*\(/,
  /\bstartVisualAnimationLoop\d*\(/, /\binitLiveCoPilotStream\d*\(/, /\brefreshBootstrap\d*\(/,
];
let remainingBootCode = bootCode;
for (const marker of bootOrder) {
  const match = marker.exec(remainingBootCode);
  assert.ok(match, 'missing or reordered DOM startup operation: ' + marker);
  remainingBootCode = remainingBootCode.slice(match.index + match[0].length);
}
const expectedStoreKeys = [
  "version","seek","redo","state","synth",
  "i18n","getState","subscribe","setUiLang","selectTab",
  "selectSection","selectProject","submitWish","switchVariant","auditionVariant",
  "toggleSectionLock","rewishSection","rerollTrack","directorCall","undoLastCopilotEdit",
  "toggleWishDock","setAutoAudition","runProsodyFix","syncPatternDsl","updateMixTrack",
  "scheduleBlueprintSave","flushBlueprintSave","getPendingSaveState","discardPendingEdits","inspectSaveConflict",
  "setConflictChoice","setAllConflictChoices","resolveSaveConflict","discardConflictAndReload","openConflictModal",
  "closeConflictModal","renderAudio","exportBundle","play","stop",
  "previewChord","previewNote","previewDrum","freeGpuVram","setGpuIdlePolicy",
  "getInstrumentCatalog","refreshBootstrap"
];
assert.deepEqual(Object.keys(env.__museStore), expectedStoreKeys);
assert.equal(env.__museStore.version, '2.5.0');
assert.equal(env.__museStore.getState().currentProject.project_id, '__sandbox__');

// Exercise the public transport with a synthetic WebAudio tick: no real audio or fetch.
const store=env.__museStore;
const timecode={textContent:''};
env.document.getElementById=(id)=>id==='transport-timecode'?timecode:null;
env.document.querySelectorAll=()=>[];
store.state.activeTab='structure';
store.state.transport.playSource='synth';
store.synth.play=(_bp, opts)=>opts.onTick({sectionId:'verse_1',globalBeat:3.75,totalBeats:24,
  sectionBeat:3.75,barInSection:1,stepInBar:3});
for (const [signature, expected] of [['6/8','02:2:2'], ['3/4','02:1:4'], ['4/4','01:4:4']]) {
  store.state.currentProject.blueprint.time_sig=signature;
  store.play(null,0);
  assert.equal(timecode.textContent,expected);
}

// Probe the exact conflict implementation used by the browser bundle, not its formatting.
const {buildSync}=require('./plugin/node_modules/esbuild');
const fixture=buildSync({entryPoints:['frontend/src/conflict-model.ts'],bundle:true,platform:'node',format:'cjs',write:false,logLevel:'silent'}).outputFiles[0].text;
const probe={exports:{}};
vm.runInNewContext(fixture,{module:probe,exports:probe.exports});
const testMerge=probe.exports._buildConflictModel;
assert.equal(typeof testMerge, 'function');
const clone=value=>JSON.parse(JSON.stringify(value));
const project={project_id:'demo',revision:1,active_variant:'A',blueprint:bp};
const server=clone(project);
server.revision=2;
const remote=server.blueprint.sections[0];
remote.track_notes.bell=[{beat:1,pitch:72,duration:.5}];
remote.drum_fill_grid.tom=[0,1];
const edited=clone(sec);
edited.key_offset_semitones=2;
edited.track_notes.flute[0].pitch=69;
edited.drum_fill_grid.rim=[0,0,1];
const merge=()=>testMerge({pid:'demo',expectedVariant:'A',baseRev:1,baseSnapshot:project,
  pendingPatch:{sections:[edited],cover_strength:.7,form_preset:'epic_5m30s'},serverResponse:{project:server}});
const plan=merge();
assert.equal(plan.hasSameFieldConflicts,false);
const replay=plan.entries.find(e=>e.field==='sections').localValue;
assert.equal(replay.track_notes.bell[0].pitch,72);
assert.equal(replay.track_notes.flute[0].pitch,69);
assert.equal(replay.drum_fill_grid.tom[1],1);
assert.equal(replay.drum_fill_grid.rim[2],1);
assert.equal(replay.key_offset_semitones,2);
for(const field of ['form_preset','cover_strength']) assert.equal(plan.entries.find(e=>e.field===field).status,'safe_replay');
remote.track_notes.flute[0].pitch=70;
assert.equal(merge().hasSameFieldConflicts,true);
remote.track_notes.flute[0].pitch=67;
remote.locked=true;
assert.equal(merge().hasSameFieldConflicts,true);
"""
        p = subprocess.run(["node", "-"], cwd=ROOT, input=script.encode(), capture_output=True, timeout=15)
        self.assertEqual(p.returncode, 0, p.stderr.decode("utf8", errors="replace"))

    def test_true_peak_oversampling_matches_reference_including_edges(self):
        for length in (1, 11, 8005, 131077):
            samples = np.random.default_rng(length).uniform(-1.0, 1.0, (length, 2))
            expected = np.abs(signal.resample_poly(samples, 4, 1, axis=0)).max()
            self.assertAlmostEqual(true_peak_4x(samples), expected, places=12)

    def test_reverb_matches_linear_convolution_across_block_boundaries(self):
        sr = 8000
        x = np.random.default_rng(45).normal(0, .1, (80001, 2))
        x0 = np.pad(x.mean(axis=1), (int(.014 * sr), 0))[:len(x)]
        clean = signal.sosfilt(rbj_highpass_sos(190, .707, sr), x0)
        wet = np.column_stack([signal.fftconvolve(clean, ir)[:len(x)]
                               for ir in _build_reverb_ir_pair(sr, 760)])
        np.testing.assert_allclose(apply_stereo_reverb(x, sr, .3),
                                   x * (1 - .18 * .3) + wet * (.42 * .3), atol=1e-12)

    def test_dry_reuse_requires_notes_instrument_and_both_wav_hashes(self):
        bp = compose_wish_blueprint("落在桌上的一串钥匙", form_preset="sketch_45s")
        track = bp.tracks_mix[0]
        frames = np.zeros((320, 2), dtype="float32")
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "source"
            with directory_session(src, create=True) as source, remix_source(None, None):
                cache = DryCache(source, bp, 8000, .04, False)
                cache.save({track.name: frames}, [12])
                wet = (src / "dry" / (track.name + ".wav")).read_bytes()
                write_session_file(source, f"stems/{track.name}.wav", lambda s: s.write(wet))
            cred = {"dry_digest": cache.digest, "stems": {track.name: {"sha256": hashlib.sha256(wet).hexdigest()}}}
            with directory_session(Path(tmp) / "dest", create=True) as target, remix_source(src, cred):
                def check():
                    return DryCache(target, bp, 8000, .04, False).restore([track.name], len(frames))
                track.gain_db -= 1
                self.assertEqual(check()[1], [12])
                old = track.instrument
                track.instrument = "other"
                self.assertIsNone(check())
                track.instrument = old
                bp.sections[0].melody_notes.append({"pitch": 68, "beat": 2})
                self.assertIsNone(check())
                bp.sections[0].melody_notes.pop()
                for directory in ("stems", "dry"):
                    path = src / directory / (track.name + ".wav")
                    path.write_bytes(wet[:-1] + b"\xff")
                    self.assertIsNone(check())
                    path.write_bytes(wet)

    def test_director_retains_compound_meter_after_structural_edits(self):
        bp = compose_wish_blueprint("长椅上的手风琴", time_sig="6/8", form_preset="sketch_45s")
        sid = bp.sections[1].id
        for action in (dict(action="duplicate_section", section_id=sid, key_offset_delta=2),
                       dict(action="modulate_section", section_id=sid, key_offset_semitones=1),
                       dict(action="change_form", form_preset="sketch_45s")):
            bp, _ = apply_director_action(bp, action)
            self.assertEqual(bp.time_sig, "6/8")
            for sec in bp.sections:
                self.assertEqual(len(sec.drum_grid["kick"]), 12)
                self.assertTrue(all(ch["beat"] == 3 * ch["bar"] for ch in sec.chords))

    def test_musicxml_polyphony_ties_and_lrc_offsets(self):
        bp = WishBlueprint(title="A & B", wish_text="纸船", genre_pack_id="citypop_1984", bpm=120, time_sig="6/8")
        bp.tracks_mix = [TrackMixSpec("vocal", "主唱", "airy_pop")]
        bp.sections = [
            SectionSpec(id="verse", kind="Verse", label="A", bars=2,
                        melody_notes=[dict(beat=2, duration=2, pitch=60), dict(beat=2, duration=2, pitch=64),
                                      dict(beat=2.5, duration=.5, pitch=67)],
                        lyric_tokens=[LyricToken("船", beat_start=2)]),
            SectionSpec(id="end", kind="Chorus", label="B", bars=1, lyric_tokens=[LyricToken("岸")])]
        root = ET.fromstring(musicxml(bp))
        self.assertEqual(root.findtext("work/work-title"), bp.title)
        self.assertEqual(root.findtext(".//time/beat-type"), "8")
        self.assertEqual(len(root.findall(".//tie[@type='start']")), 2)
        self.assertEqual(len(root.findall(".//tie[@type='stop']")), 2)
        self.assertEqual(len(root.findall(".//chord")), 2)
        self.assertEqual(root.findtext(".//lyric/text"), "船")
        self.assertIsNotNone(root.find(".//backup"))
        self.assertIn("[00:03.00]岸", lyrics_lrc(bp))

    def test_zip_certificate_covers_each_and_only_released_file(self):
        bp = compose_wish_blueprint("海风拂过纸杯", form_preset="sketch_45s", time_sig="3/4",
                                    genre_pack_id="indie_folk_ballad")
        bp.sections = [next(s for s in bp.sections if s.kind == "Verse")]
        with tempfile.TemporaryDirectory() as tmp:
            result = export_project_bundle(bp, Path(tmp) / "out", sample_rate=8000)
            self.assertTrue(result["bundle_zip"], result.get("release_block_reasons"))
            with ZipFile(result["bundle_zip"]) as z:
                cert_name = "COMMERCIAL_PROVENANCE.json"
                cert = json.loads(z.read(cert_name))
                signature = cert.pop("signature_sha256")
                body = json.dumps(cert, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
                self.assertEqual(hashlib.sha256(body).hexdigest(), signature)
                self.assertTrue(cert["release_qualified"] and cert["qa_passed"])
                names = set(z.namelist()) - {cert_name}
                self.assertTrue({"score.musicxml", "lyrics.lrc", "master.wav"} <= names)
                self.assertFalse(any(n.startswith(("dry/", ".history/")) for n in names))
                self.assertEqual(names, set(cert["files_sha256"]))
                for name in names:
                    self.assertEqual(hashlib.sha256(z.read(name)).hexdigest(), cert["files_sha256"][name])
                self.assertIn(bp.sections[0].lyric_tokens[0].text, z.read("lyrics.lrc").decode("utf8"))
                self.assertEqual(ET.fromstring(z.read("score.musicxml")).tag, "score-partwise")

