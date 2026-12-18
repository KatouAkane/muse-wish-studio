"""Wave 1 Producer Review Desk (plugin/) regressions & interactive behavior tests."""
from __future__ import annotations

import json
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugin"


class Wave1ProducerReviewDeskTests(unittest.TestCase):
    def test_css_and_ts_design_tokens_and_bug_fixes(self):
        css = (PLUGIN / "src" / "app-styles.css").read_text(encoding="utf-8")
        render_ts = (PLUGIN / "src" / "app" / "render.ts").read_text(encoding="utf-8")
        ctrl_ts = (PLUGIN / "src" / "app" / "controller.ts").read_text(encoding="utf-8")
        client_ts = (PLUGIN / "src" / "app-client.ts").read_text(encoding="utf-8")
        all_src = css + render_ts + ctrl_ts + client_ts

        # BUG-1: 960px single-column lock removed, widened to ~1600px
        self.assertNotIn("max-width: 960px", css)
        self.assertNotIn("max-width:960px", css)
        self.assertIn("max-width: 1600px", css)

        # BUG-2: 4-line lyrics truncation removed
        self.assertNotIn("lines.slice(0, 4)", render_ts)
        self.assertNotIn(".slice(0,4)", render_ts)

        # Design system hygiene: zero colored emoji, zero external CDN, zero transition:all
        self.assertNotRegex(all_src, r"[\U0001f300-\U0001faff]")
        self.assertNotRegex(all_src, r"https?://(?:cdn|fonts\.googleapis|unpkg|jsdelivr)")
        self.assertNotRegex(css, r"transition\s*:\s*all\b")
        self.assertNotRegex(css, r"\.mw-select\s*\{[^}]*display\s*:\s*block")

        # Dual theme tokens & vertical fader + AI 模型显存 indicator preserved
        self.assertIn('[data-theme="light"]', css)
        self.assertIn(".mw-fader-well", css)
        self.assertIn(".mw-channel-strip", css)
        self.assertIn("AI 模型显存", render_ts)
        self.assertIn("new App({ name: '音愿迷你调音台', version: '5.0.0' }, {})", ctrl_ts)

    def test_node_interactive_desk_behaviors(self):
        script = r"""
const assert = require('node:assert/strict');
const { buildSync } = require('./plugin/node_modules/esbuild');

// Minimal DOM & Browser sandbox for testing real compiled controller, synth & render
class FakeNode {
  constructor(tag, ns = null) {
    this.tagName = String(tag).toUpperCase();
    this.ns = ns;
    this.attrs = {};
    this.style = {};
    this.children = [];
    this.listeners = {};
    this._text = '';
    this.value = '';
    this.checked = false;
    this.disabled = false;
    this.classList = {
      add: (...cls) => {
        const set = new Set((this.className || '').split(/\s+/).filter(Boolean));
        for (const c of cls) set.add(c);
        this.className = [...set].join(' ');
      },
      remove: (...cls) => {
        const set = new Set((this.className || '').split(/\s+/).filter(Boolean));
        for (const c of cls) set.delete(c);
        this.className = [...set].join(' ');
      },
    };
  }
  get className() { return this.attrs.class || ''; }
  set className(v) { this.attrs.class = String(v); }
  get id() { return this.attrs.id || ''; }
  set id(v) { this.attrs.id = String(v); }
  get innerHTML() { return ''; }
  set innerHTML(_v) { this.children = []; this._text = ''; }
  get textContent() {
    if (this.children.length) return this.children.map((c) => c.textContent).join('');
    return this._text;
  }
  set textContent(v) { this.children = []; this._text = String(v); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  appendChild(child) { this.children.push(child); return child; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  scrollIntoView() {}
  click() {
    for (const fn of this.listeners.click || []) fn({ target: this, currentTarget: this, stopPropagation() {}, preventDefault() {} });
  }
  find(pred) {
    if (pred(this)) return this;
    for (const c of this.children) {
      if (c instanceof FakeNode) {
        const found = c.find(pred);
        if (found) return found;
      }
    }
    return null;
  }
  findAll(pred, acc = []) {
    if (pred(this)) acc.push(this);
    for (const c of this.children) {
      if (c instanceof FakeNode) c.findAll(pred, acc);
    }
    return acc;
  }
}

class FakeText {
  constructor(text) { this.textContent = String(text); }
}

const appRoot = new FakeNode('div');
appRoot.id = 'app';
const storageMap = new Map();
const sentMessages = [];
const clipboardWrites = [];
const toolCalls = [];

globalThis.window = {
  innerWidth: 1440,
  localStorage: {
    getItem: (k) => (storageMap.has(k) ? storageMap.get(k) : null),
    setItem: (k, v) => storageMap.set(k, String(v)),
  },
  setTimeout: (fn) => { fn(); return 1; },
  clearTimeout: () => {},
  setInterval: () => 42,
  clearInterval: () => {},
  addEventListener: () => {},
  removeEventListener: () => {},
};
globalThis.document = {
  getElementById: (id) => (id === 'app' ? appRoot : appRoot.find((n) => n.id === id)),
  createElement: (tag) => new FakeNode(tag),
  createElementNS: (ns, tag) => new FakeNode(tag, ns),
  createTextNode: (txt) => new FakeText(txt),
  querySelectorAll: () => [],
};
Object.defineProperty(globalThis, 'navigator', {
  configurable: true,
  value: { clipboard: { writeText: async (txt) => { clipboardWrites.push(txt); } } },
});

// Compile a tiny test bundle importing controller, synth and render
const bundled = buildSync({
  stdin: {
    contents: `
      import * as ctrl from './plugin/src/app/controller.ts';
      import { synth } from './plugin/src/app/synth.ts';
      import { render } from './plugin/src/app/render.ts';
      export { ctrl, synth, render };
    `,
    resolveDir: process.cwd(),
    loader: 'ts',
  },
  bundle: true,
  format: 'cjs',
  platform: 'node',
  write: false,
  logLevel: 'silent',
}).outputFiles[0].text;

const mod = { exports: {} };
const fn = new Function('require', 'module', 'exports', bundled);
fn(require, mod, mod.exports);
const { ctrl, synth, render } = mod.exports;

ctrl.attachRenderer(render);
ctrl.app.sendMessage = async (msg) => { sentMessages.push(msg); return {}; };
ctrl.app.callServerTool = async ({ name, arguments: args }) => {
  toolCalls.push({ name, args });
  if (name === 'musewish_reroll_track') {
    const nextSnap = JSON.parse(JSON.stringify(ctrl.state.snapshot));
    nextSnap.active_project.blueprint.sections[1].melody_notes = [{ beat: 0, pitch: 74, duration: 1 }];
    return { structuredContent: nextSnap };
  }
  return { structuredContent: ctrl.state.snapshot };
};

// Stub WebAudio for MiniWishSynth loop test
const fakeGain = () => ({ gain: { value: 1, setValueAtTime() {}, linearRampToValueAtTime() {}, exponentialRampToValueAtTime() {}, setTargetAtTime() {} }, connect() {}, disconnect() {} });
const fakeAudioCtx = {
  currentTime: 0,
  sampleRate: 44100,
  state: 'running',
  destination: {},
  createGain: fakeGain,
  createStereoPanner: () => ({ pan: { value: 0 }, connect() {}, disconnect() {} }),
  createDynamicsCompressor: () => ({ threshold: { value: 0 }, ratio: { value: 1 }, connect() {} }),
  createBuffer: () => ({ getChannelData: () => new Float32Array(100) }),
  createOscillator: () => ({ type: 'sine', frequency: { setValueAtTime() {}, exponentialRampToValueAtTime() {} }, connect() {}, start() {}, stop() {} }),
  createBiquadFilter: () => ({ type: 'lowpass', frequency: { value: 1000, setValueAtTime() {}, exponentialRampToValueAtTime() {} }, connect() {} }),
  createBufferSource: () => ({ buffer: null, connect() {}, start() {}, stop() {} }),
};
globalThis.window.AudioContext = function () { return fakeAudioCtx; };

function makeSnapshot(withG5 = false) {
  const chorusLines = [
    '海风吹过便利店的玻璃门',
    '半罐温汽水映着末班车灯',
    '耳机线绕过褪色的站牌',
    '路灯把影子拉成柔软节拍',
    '第5句完整展示绝不截断',
    '第6句夏夜微凉回声绵长',
    '第7句告别白日喧嚣人海',
    '第8句把心事留给晚风来听',
  ];
  const gates = {
    G1_true_peak: { score: 98, passed: true, summary: 'TP -1.2 dBTP' },
    G2_loudness_dynamics: { score: 94, passed: true, summary: '-14.1 LUFS' },
    G3_harmonic_alignment: { score: 91, passed: true, summary: 'Harmonic OK' },
    G4_prosody_and_cliche: { score: 78, passed: false, summary: '1 prosody conflict' },
  };
  if (withG5) {
    gates.G5_acoustic_clarity = { score: 89, passed: true, summary: 'Pitch OK' };
  }
  return {
    active_project_id: 'mw_demo_1',
    tier: 1,
    studio: { online: true, url: 'http://127.0.0.1:8765' },
    packs: [{ id: 'citypop_1984', name: 'City Pop 1984', default_bpm: 108 }],
    projects: [{ project_id: 'mw_demo_1', title: '夏夜末班车', bpm: 108, language_mode: 'zh', qa_score: 88 }],
    active_project: {
      project_id: 'mw_demo_1',
      revision: 3,
      engine_mode: 'symbolic_whitebox',
      active_variant: 'A',
      has_master_wav: true,
      has_bundle_zip: true,
      qa_report: { passed: false, overall_score: 88, gates },
      prosody_overview: {
        prosody_score: 82,
        passed: false,
        linter_score: 100,
        banned_p0_count: 0,
        conflict_count: 1,
        mode: 'zh',
        issues: [],
        prosody_conflicts: [
          {
            section_id: 'chorus_1',
            section_label: '副歌 1',
            text: '汽水',
            phonetic: 'qi4 shui3',
            candidates: ['橘茶'],
            hint: '上行旋律与去声冲突',
          },
        ],
      },
      blueprint: {
        title: '夏夜末班车',
        wish_text: '昭和夏夜便利店与末班电车',
        genre_pack_id: 'citypop_1984',
        bpm: 108,
        time_sig: '4/4',
        key_root: 'F',
        scale_mode: 'major',
        language_mode: 'zh',
        vocal_gender: 'female',
        total_bars: 12,
        duration_seconds: 27,
        tracks_mix: [
          { name: 'vocal', role: 'lead', label: '主旋律', gain_db: -1.5, instrument: 'Vocal Guide' },
          { name: 'chords', role: 'harmony', label: '电钢和弦', gain_db: -3.0, instrument: 'Rhodes EP' },
          { name: 'drums', role: 'drums', label: '鼓组', gain_db: -2.0, instrument: '80s Kit' },
        ],
        sections: [
          { id: 'intro_1', label: '前奏', kind: 'Intro', bars: 4, energy: 0.45, locked: false, prosody_conflict_count: 0, lyrics_lines: [], lyric_tokens: [], chords: [{ bar: 0, symbol: 'Fmaj7', midi_voicing: [65, 69, 72, 76] }] },
          {
            id: 'chorus_1',
            label: '副歌 1',
            kind: 'Chorus',
            bars: 8,
            energy: 0.88,
            locked: false,
            prosody_conflict_count: 1,
            lyrics_lines: chorusLines,
            lyric_tokens: [
              { text: '海风', phonetic: 'hai3 feng1', tone_or_stress: 3, prosody_ok: true },
              { text: '汽水', phonetic: 'qi4 shui3', tone_or_stress: 4, prosody_ok: false, issue_hint: '去声倒字', candidates: ['橘茶'] },
            ],
            chords: [{ bar: 0, symbol: 'Bbmaj7', midi_voicing: [70, 74, 77, 81] }],
            melody_notes: [{ beat: 0, pitch: 72, duration: 1 }],
          },
        ],
      },
    },
  };
}

// 1. Empty state onboarding with clickable sample wishes
ctrl.applySnapshot({ active_project_id: null, active_project: null, projects: [], packs: [] });
const sampleBtns = appRoot.findAll((n) => n.getAttribute('data-sample-wish') !== null);
assert.equal(sampleBtns.length, 4, 'Empty onboarding must show 4 clickable sample wishes');
sampleBtns[0].click();
assert.ok(ctrl.state.wishText.includes('City Pop'), 'Clicking sample wish must populate wish text');

// 2. Wide desktop (1440x900) 3-zone layout + ALL 8 lyrics lines (zero truncation)
ctrl.applySnapshot(makeSnapshot(false));
assert.ok(appRoot.find((n) => n.className.includes('is-global')));
assert.ok(appRoot.find((n) => n.id === 'mw-transport-bar'));
assert.ok(appRoot.find((n) => n.id === 'mw-structure-map'));
assert.ok(appRoot.find((n) => n.id === 'mw-lyrics-pane'));
assert.ok(appRoot.find((n) => n.id === 'mw-mixer-pane'));
const renderedLines = appRoot.findAll((n) => n.getAttribute('data-lyric-line') !== null);
assert.equal(renderedLines.length, 8, 'All 8 lyrics lines must render without 4-line truncation');

// 3. QA lamps: 4 lamps when G5 N/A, 5 lamps when G5 present; drawer shows actionable fixes & collapsed G5 note
let lamps = appRoot.findAll((n) => n.getAttribute('data-gate-lamp') !== null);
assert.deepEqual(lamps.map((l) => l.getAttribute('data-gate-lamp')), ['G1', 'G2', 'G3', 'G4']);
lamps[3].click(); // open QA drawer on G4
const qaDrawer = appRoot.find((n) => n.id === 'mw-qa-drawer');
assert.ok(qaDrawer, 'Clicking QA lamp must open QA drawer');
assert.ok(qaDrawer.textContent.includes('G5 音准与清晰度：当前为纯白盒/未适用'));
assert.ok(qaDrawer.textContent.includes('副歌 1 第 2 句「汽水」'));

// Apply 1-click quick fix from QA drawer -> creates A/B comparison!
const issues = ctrl.buildActionableIssues(ctrl.state.snapshot.active_project, ctrl.getEffectiveBlueprint());
assert.equal(issues.length, 1);
assert.equal(issues[0].candidate, '橘茶');
ctrl.handleApplyQuickFix(issues[0]);
assert.ok(ctrl.state.abCompare?.active && ctrl.state.abCompare.slot === 'B');
assert.ok(ctrl.getEffectiveBlueprint().sections[1].lyrics_lines[1].includes('橘茶'));
ctrl.handleSwitchAbSlot('A');
assert.ok(ctrl.getEffectiveBlueprint().sections[1].lyrics_lines[1].includes('汽水'));
ctrl.handleSwitchAbSlot('B');
assert.ok(ctrl.getEffectiveBlueprint().sections[1].lyrics_lines[1].includes('橘茶'));
ctrl.handleAdoptAbVersion();
assert.equal(ctrl.state.abCompare, null);
assert.ok(ctrl.state.snapshot.active_project.blueprint.sections[1].lyrics_lines[1].includes('橘茶'));

// Verify G5 lamp renders when G5 is evaluated
ctrl.applySnapshot(makeSnapshot(true));
lamps = appRoot.findAll((n) => n.getAttribute('data-gate-lamp') !== null);
assert.deepEqual(lamps.map((l) => l.getAttribute('data-gate-lamp')), ['G1', 'G2', 'G3', 'G4', 'G5']);

// 4. Inline lyric floating toolbar + inline edit -> A/B compare
ctrl.handleSelectLyricLine('chorus_1', 0);
assert.ok(appRoot.find((n) => n.id === 'mw-line-float'), 'Clicking a lyric line must reveal inline floating toolbar');
ctrl.handleStartInlineEdit('chorus_1', 0);
assert.ok(appRoot.find((n) => n.id === 'mw-inline-editor'), 'Clicking edit must show inline editor');
ctrl.state.editingLine.text = '海风拂过街角温暖的玻璃门';
ctrl.handlePreviewLyricEdit();
assert.ok(ctrl.state.abCompare?.active && ctrl.state.abCompare.slot === 'B');
assert.equal(ctrl.getEffectiveBlueprint().sections[1].lyrics_lines[0], '海风拂过街角温暖的玻璃门');
ctrl.handleDiscardAbCompare();

// 5. Reroll track captures A/B comparison automatically
(async () => {
  await ctrl.handleRerollTrack('vocal', 'chorus_1');
  assert.ok(ctrl.state.abCompare?.active && ctrl.state.abCompare.source === 'reroll');
  assert.equal(ctrl.state.abCompare.versionA.sections[1].melody_notes[0].pitch, 72);
  assert.equal(ctrl.state.abCompare.versionB.sections[1].melody_notes[0].pitch, 74);

  // 6. Single-section loop playback in MiniWishSynth wraps seamlessly
  ctrl.handleToggleSectionLoop('chorus_1');
  assert.equal(ctrl.state.loopSectionId, 'chorus_1');
  assert.equal(synth.isPlaying, true);
  assert.equal(synth.loopMode, true);
  synth.currentStep16 = synth.totalSteps16;
  synth.nextStepTime = 0;
  synth.scheduler();
  assert.equal(synth.isPlaying, true, 'Loop mode must wrap instead of stopping');
  assert.ok(synth.currentStep16 > 0 && synth.currentStep16 < synth.totalSteps16);
  ctrl.stopAllPlayback();

  // 7. Collapsible mixer + width persistence in global storage isolated from aux_pane
  ctrl.setMixerWidth(410);
  ctrl.toggleMixerCollapsed();
  assert.equal(appRoot.find((n) => n.id === 'mw-mixer-pane'), null, 'Collapsed mixer must disappear');
  const savedGlobal = JSON.parse(storageMap.get(ctrl.GLOBAL_PREFS_KEY));
  assert.equal(savedGlobal.mixerCollapsed, true);
  assert.equal(savedGlobal.mixerWidth, 410);

  // 8. Narrow aux_pane (<= 520px) switches to single-line flow & persists separately
  globalThis.window.innerWidth = 460;
  ctrl.syncLayoutMode();
  assert.ok(appRoot.find((n) => n.className.includes('is-aux')));
  assert.ok(appRoot.find((n) => n.id === 'mw-aux-header'));
  assert.ok(appRoot.find((n) => n.id === 'mw-aux-open-full'));
  assert.equal(appRoot.find((n) => n.id === 'mw-mixer-pane'), null);
  ctrl.toggleQaDrawer('G1');
  assert.ok(storageMap.has(ctrl.AUX_PREFS_KEY), 'aux_pane must persist under its own storage key');
  const stillGlobal = JSON.parse(storageMap.get(ctrl.GLOBAL_PREFS_KEY));
  assert.equal(stillGlobal.mixerWidth, 410, 'aux_pane changes must not overwrite global preferences');

  console.log('WAVE1_INTERACTIVE_OK');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""
        proc = subprocess.run(
            ["node", "-e", script],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        if proc.returncode != 0:
            self.fail(f"Node Wave 1 interactive test failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
        self.assertIn("WAVE1_INTERACTIVE_OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
