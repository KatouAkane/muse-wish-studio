/** Stable UI fields are typed; external REST and saved project records may contain extensions. */
export type WireRecord = Record<string, any>;
export type StudioLanguage = 'zh' | 'ja' | 'en';
export type Listener = (state:StudioState,reason:string)=>void;
export interface Section extends WireRecord {id:string; bars:number; locked?:boolean;}
export interface Blueprint extends WireRecord {bpm:number; sections:Section[]; tracks_mix?:WireRecord[];}
export interface Project extends WireRecord {
  project_id:string; active_variant:string; revision?:number; isSandbox?:boolean;
  blueprint:Blueprint; variants?:Record<string,Blueprint>; artifacts?:Record<string,string>;
}
export interface WishForm extends WireRecord {
  wish_text:string; genre_pack_id:string; language_mode:string; vocal_gender:string; ambience_texture:string;
  form_preset:string; target_duration_seconds:number|null; mood_x:number; mood_y:number; style_dna_id:string; auto_render:boolean;
}
export interface TransportState {
  playing:boolean; loop:boolean; playSource:'synth'|'wav'; globalBeat:number; totalBeats:number;
  playingSectionId:string|null; sectionBeat:number; stepInBar:number; activeChordSymbol:string;
}
export interface StudioState {
  uiLang:StudioLanguage; busy:boolean; packs:WireRecord[]; projects:WireRecord[]; personas:WireRecord[];
  enginesStatus:WireRecord|null; currentProject:Project|null; artifactUrls:Record<string,string>;
  activeSectionId:string|null; activeTab:string; rollLayer:string; preferEdgeTts:boolean; autoAudition:boolean;
  dockCollapsed:boolean; undoDepth:number; lastCopilotSummary:string; instrumentCatalog:InstrumentCatalog|null;
  lyricLint:WireRecord; lastStyleDna:WireRecord|null; lastHumMotif:WireRecord|null; lastExportResult:WireRecord|null;
  rewishTargetSectionId:string|null; wishForm:WishForm; transport:TransportState;
  jobPending?:boolean; scrubbing?:boolean; liveG4?:WireRecord|null;
}
export interface Instrument {id:string; label_zh?:string; label_ja?:string; label_en?:string;}
export type InstrumentCatalog = Record<string,Instrument[]>;
export interface SequencerTick {
  sectionId:string; globalBeat:number; totalBeats:number; sectionBeat:number;
  stepInBar:number; barInSection:number; chordSymbol?:string;
}
export interface PlaybackOptions {
  sectionId?:string|null; startBeat?:number; loop?:boolean;
  onTick?:(tick:SequencerTick)=>void; onEnded?:()=>void;
}
export interface WebSynth {
  ctx:AudioContext|null; mixA?:GainNode; mixB?:GainNode; loop:boolean; peakMeters?:AnalyserNode[];
  setBlueprint(blueprint:Blueprint|null):void;
  play(blueprint:Blueprint,options?:PlaybackOptions):void;
  stop():void;
  ensureContext():AudioContext;
  attachMediaElement(element:HTMLMediaElement,reference?:HTMLMediaElement):void;
  previewChord(voicing:number[],symbol?:string):void;
  previewNote(pitch:number,trackName?:string):void;
  previewDrum(lane:string):void;
  getFrequencyData(buffer:Uint8Array):boolean;
  readPeak(meter:AnalyserNode|null|undefined):number;
  decayMeters(decay?:number):Record<string,number>;
  applyTracksMix(tracks:WireRecord[]):void;
  triggerChord(voicing:number[],duration:number,velocity?:number,when?:number,instrument?:string,bus?:string):void;
  triggerMelodyNote(pitch:number,duration:number,velocity?:number,when?:number,instrument?:string,bus?:string):void;
  triggerBassNote(pitch:number,duration:number,velocity?:number,when?:number,instrument?:string,bus?:string):void;
  triggerArpNote(pitch:number,duration:number,velocity?:number,when?:number,instrument?:string,bus?:string):void;
  triggerDrum(lane:string,velocity?:number,when?:number,instrument?:string,bus?:string):void;
}
export interface HumRecorder {
  readonly isRecording:boolean;
  start(onLevel:(level:number)=>void):Promise<void>;
  stop():Promise<Blob|null>;
}
export type StudioRequest = Omit<RequestInit,'body'> & {body?:unknown};
export type ApiRequest = <T=WireRecord>(path:string,options?:StudioRequest)=>Promise<T>;
export interface StudioHttpError extends Error {status?:number; detail?:string;}
export type SaveStatus = 'idle'|'dirty'|'saving'|'failed'|'conflict';
export type Choice = 'local'|'server'|null;
export interface ConflictEntry {
  id:string; field:string; subKey:string|null; label:string; status:string;
  baseValue:any; localValue:any; serverValue:any; // Versioned API JSON.
  baseDisplay:string; localDisplay:string; serverDisplay:string; choice:Choice;
  remotelyLocked:boolean; reason?:string;
}
export interface ConflictModel {
  projectId:string; expectedVariant:string; baseRevision:number;
  serverRevision:number|null; serverVariant:string|null; serverResponse:WireRecord|null; serverProject:Project|null;
  detail:string; fetchError:string|null; variantMismatch:boolean; isLockedSectionConflict:boolean; entries:ConflictEntry[];
  hasSameFieldConflicts:boolean; hasNonOverlappingReplays:boolean; canAutoSafeReplay:boolean; allResolved:boolean;
}
/** Public conflict details intentionally exclude the raw server project and response. */
export type ConflictSummary = Omit<ConflictModel,'serverResponse'|'serverProject'>;
export interface ConflictInput {
  pid:string; expectedVariant:string; baseRev:number; baseSnapshot:Project|null;
  pendingPatch:WireRecord; serverResponse:WireRecord|null; errorDetail?:string;
  fetchError?:string|null; previousConflict?:ConflictModel|null;
}
export interface SaveQueue {
  projectId:string|null; activeVariant:string|null; baseRevision:number|null;
  baseSnapshot:Project|null; patch:WireRecord|null; inFlightPatch:WireRecord|null; postResolvePatch:WireRecord|null;
  timer:number|null; inFlight:Promise<SaveOutcome>|null; lastError:StudioHttpError|null;
  lastStatus:SaveStatus; conflict:ConflictModel|null; dirty:boolean;
}
export interface SaveContext {
  _viewGen:number; _saveSeq:number; _discardEpoch:number; _tokenPatch:boolean;
  _confirmedSnapshot:Project|null; _resolveInFlight:Promise<SaveOutcome>|null; _saveQueue:SaveQueue;
}
export type ProjectTransitionOutcome = void | {aborted:boolean; reason:string};
export interface SaveOutcome extends WireRecord {status?:string; ok?:boolean;}
export interface PendingSaveState {
  projectId:string|null; activeVariant:string|null; baseRevision:number|null; dirty:boolean; patch:WireRecord|null;
  hasInFlight:boolean; lastError:string|null; hasConflict:boolean; status:SaveStatus; conflict:ConflictSummary|null;
}
