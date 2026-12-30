// Migrated from 273b6ec frontend/studio.js:6790–6861.
import {installActions} from './actions.js';
import {installConflict} from './conflict.js';
import {installInteractions} from './interactions/index.js';
import {I18N} from './localization.js';
import {installLive} from './live.js';
import {escapeHtml,formatDuration,getScalePitchClasses,isBlackKey,midiToNoteName,toneBadgeText} from './music.js';
import type {StudioControls,StudioGlobal,StudioPublicStore,StudioRuntime} from './runtime.js';
import {createSaveContext} from './save-context.js';
import {installSaves} from './saves.js';
import {BUILTIN_INSTRUMENT_CATALOG,createInitialState,installState} from './state.js';

/** Construct a single legacy-compatible store, then retain the original DOM-ready order. */
export function mountStudio(global:StudioGlobal):void {
  const runtime = {
    global,I18N,BUILTIN_INSTRUMENT_CATALOG,
    escapeHtml,formatDuration,getScalePitchClasses,isBlackKey,midiToNoteName,toneBadgeText,
    ...createInitialState(global),...createSaveContext(),
  } as StudioRuntime;
  Object.assign(runtime,installState(runtime));
  Object.assign(runtime,installConflict(runtime));
  Object.assign(runtime,installSaves(runtime));
  Object.assign(runtime,installActions(runtime));
  Object.assign(runtime,installLive(runtime));
  installInteractions(runtime);
  const {
    synth, state, listeners, showToast, apiRequest, setConflictChoice,
    setAllConflictChoices, inspectSaveConflict, openConflictModal, closeConflictModal, resolveSaveConflict, discardConflictAndReload,
    getPendingSaveState, discardPendingEdits, flushBlueprintSave, ensureSavedBeforeAction, scheduleBlueprintSave, applyProjectResponse,
    refreshBootstrap, selectProject, submitWish, switchVariant, auditionVariant, toggleSectionLock,
    rewishSection, rerollTrack, toggleWishDock, setAutoAudition, directorCall, undoLastCopilotEdit,
    initLiveCoPilotStream, runProsodyFix, syncPatternDsl, renderAudio, exportBundle, startPlayback,
    stopPlayback, startVisualAnimationLoop, setupXyPadEvents, setupPianoRollEvents, updateMixTrack, renderAll,
    openModal, closeModal, freeGpuVram, setGpuIdlePolicy, selectTab, selectSection,
    setUiLang, byId, seek, runJob, bindAllEvents,
  } = runtime;

  const museStore:StudioPublicStore = {
    version: "2.5.0",
    seek,
    redo: () => undoLastCopilotEdit(true),
    state,
    synth,
    i18n: I18N,
    getState: () => JSON.parse(JSON.stringify(state)),
    subscribe: (fn) => {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
    setUiLang,
    selectTab,
    selectSection,
    selectProject,
    submitWish,
    switchVariant,
    auditionVariant,
    toggleSectionLock,
    rewishSection,
    rerollTrack,
    directorCall,
    undoLastCopilotEdit,
    toggleWishDock,
    setAutoAudition,
    runProsodyFix,
    syncPatternDsl,
    updateMixTrack,
    scheduleBlueprintSave,
    flushBlueprintSave,
    getPendingSaveState,
    discardPendingEdits,
    inspectSaveConflict,
    setConflictChoice,
    setAllConflictChoices,
    resolveSaveConflict,
    discardConflictAndReload,
    openConflictModal,
    closeConflictModal,
    renderAudio,
    exportBundle,
    play: startPlayback,
    stop: stopPlayback,
    previewChord: (voicing, symbol) => synth.previewChord(voicing, symbol),
    previewNote: (pitch, trackName) => synth.previewNote(pitch, trackName),
    previewDrum: (lane) => synth.previewDrum(lane),
    freeGpuVram,
    setGpuIdlePolicy,
    getInstrumentCatalog: () => state.instrumentCatalog || BUILTIN_INSTRUMENT_CATALOG,
    refreshBootstrap,
  };

  global.__museStore = museStore;

  // ====================================================================
  // 13. Boot Sequence
  // ====================================================================

  document.addEventListener("DOMContentLoaded", () => {
    bindAllEvents();
    const controls:StudioControls = {state, byId, showToast, runJob, apiRequest, openModal, closeModal,
      applyProjectResponse, renderAll, stopPlayback, ensureSavedBeforeAction, getPendingSaveState};
    global.MusePerformance?.bind?.(controls);
    global.MuseMV?.bind?.(controls);
    setupXyPadEvents();
    setupPianoRollEvents();
    renderAll();
    startVisualAnimationLoop();
    initLiveCoPilotStream();
    refreshBootstrap();
  });
}
