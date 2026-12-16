/** Interaction ports shared by one studio instance. Wire fields retain server compatibility. */
import type { StudioElementLookup } from './dom.js';
import type { Section, StudioRequest, WireRecord } from '../types.js';

export interface RollDrag {
  mode: 'move' | 'resize' | null;
  noteIdx: number;
  startBeatOffset: number;
  lastPitch: number;
  dirty: boolean;
}

export interface RollNote {
  beat: number;
  pitch: number;
  duration: number;
  velocity?: number;
}

export interface RollMetrics {
  canvas: HTMLCanvasElement | null;
  sec: Section | null;
  notes: RollNote[];
  bars: number;
  totalBeats: number;
  minPitch: number;
  maxPitch: number;
  rows: number;
  rowH: number;
  beatW: number;
  cssW: number;
  cssH: number;
}

export interface InteractionPorts {
  startVisualAnimationLoop: () => void;
  drawXyPad: () => void;
  setupXyPadEvents: () => void;
  PIANO_KEY_W: number;
  rollDrag: RollDrag;
  layers: Record<string, string>;
  rollTrackName: () => string;
  rollEvents: (section: WireRecord | null) => RollNote[];
  getRollMetrics: () => RollMetrics;
  drawPianoRoll: () => void;
  setupPianoRollEvents: () => void;
  applyI18nToStaticDom: () => void;
  populatePacksSelect: () => void;
  populatePersonasSelect: (selectedId?: string | null) => void;
  populateProjectsSelect: () => void;
  renderTopBarState: () => void;
  renderEngineCapsule: () => void;
  renderVariantCards: () => void;
  renderStylePullSheet: (dna: WireRecord | null) => void;
  renderHumMotifCard: (motif: WireRecord | null) => void;
  renderSectionPills: () => void;
  renderStructureTab: () => void;
  renderLyricsTab: () => void;
  renderPianoRollTab: () => void;
  renderDrumMatrix: (section: WireRecord | null) => void;
  engrave: (printNow?: boolean) => Promise<void>;
  renderPreviewTab: () => void;
  syncVinylActiveLine: (sectionId: string, sectionBeat: number) => void;
  renderMixerDock: () => void;
  updateMixTrack: (trackName: string, patch: WireRecord) => void;
  renderAll: () => void;
  openModal: (id: string) => void;
  closeModal: (id: string) => void;
  openPlusBridgeModal: () => void;
  openRewishModal: (sectionId: string, prefillInstruction?: string) => void;
  openEnginesModal: () => Promise<void>;
  freeGpuVram: () => Promise<WireRecord | null>;
  setGpuIdlePolicy: (idleUnloadSec: number | string) => Promise<WireRecord | null>;
  refreshEnginesModalContent: (skipFetch?: boolean) => Promise<void>;
  renderExportModalContent: (response: WireRecord) => void;
  selectTab: (tabName: string) => void;
  selectSection: (sectionId: string) => void;
  setUiLang: (lang: string) => void;
  byId: StudioElementLookup;
  iconMarkup: (name: string) => string;
  icon: (name: string) => string;
  preference: (key: string, value?: string) => string | null | undefined;
  narrow: () => boolean;
  setupPanels: () => void;
  barLength: (blueprint?: WireRecord | null) => number;
  accentSteps: () => number;
  contour: (section: WireRecord) => string;
  drawWaveform: (blueprint: WireRecord | null) => void;
  paintSeek: (seconds: number) => void;
  tickWav: () => void;
  seek: (seconds: string | number) => void;
  runJob: (projectId: string, action: string, request?: StudioRequest) => Promise<WireRecord>;
  optionsFor: (labels: Record<string, string>, current: string) => string;
  chordColors: (section: WireRecord, index: number) => Promise<void>;
  editToken: (token: WireRecord) => void;
  editFx: (track: WireRecord) => void;
  drawVelocity: (metrics: RollMetrics, dpr: number) => void;
  setupStudioTools: () => void;
  bindAllEvents: () => void;
}
