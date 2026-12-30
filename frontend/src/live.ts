// Migrated from 273b6ec frontend/studio.js:3168–3418 and 3655–3817.
import type {StudioRuntime} from './runtime.js';
import type {SequencerTick,WireRecord} from './types.js';
export function installLive(scope:StudioRuntime):Pick<StudioRuntime,'reportUiFocus'|'updateHistoryControls'|'updateCopilotUndoButton'|'toggleWishDock'|'setAutoAudition'|'directorCall'|'undoLastCopilotEdit'|'initLiveCoPilotStream'|'handleSequencerTick'|'startPlayback'|'compareMix'|'stopPlayback'|'updateTransportUI'> {
  const {global, synth, state, _saveQueue} = scope;
  const auditionTrackInstrument:StudioRuntime['auditionTrackInstrument']=(...args)=>scope.auditionTrackInstrument(...args);
  const emitChange:StudioRuntime['emitChange']=(...args)=>scope.emitChange(...args);
  const t:StudioRuntime['t']=(...args)=>scope.t(...args);
  const getBlueprint:StudioRuntime['getBlueprint']=(...args)=>scope.getBlueprint(...args);
  const setBusy:StudioRuntime['setBusy']=(...args)=>scope.setBusy(...args);
  const showToast:StudioRuntime['showToast']=(...args)=>scope.showToast(...args);
  const apiRequest:StudioRuntime['apiRequest']=(path,options)=>scope.apiRequest(path,options);
  const ensurePersistedProject:StudioRuntime['ensurePersistedProject']=(...args)=>scope.ensurePersistedProject(...args);
  const getPendingSaveState:StudioRuntime['getPendingSaveState']=(...args)=>scope.getPendingSaveState(...args);
  const ensureSavedBeforeAction:StudioRuntime['ensureSavedBeforeAction']=(...args)=>scope.ensureSavedBeforeAction(...args);
  const applyProjectResponse:StudioRuntime['applyProjectResponse']=(...args)=>scope.applyProjectResponse(...args);
  const refreshProjectsList:StudioRuntime['refreshProjectsList']=(...args)=>scope.refreshProjectsList(...args);
  const drawXyPad:StudioRuntime['drawXyPad']=(...args)=>scope.drawXyPad(...args);
  const drawPianoRoll:StudioRuntime['drawPianoRoll']=(...args)=>scope.drawPianoRoll(...args);
  const populateProjectsSelect:StudioRuntime['populateProjectsSelect']=(...args)=>scope.populateProjectsSelect(...args);
  const selectTab:StudioRuntime['selectTab']=(...args)=>scope.selectTab(...args);
  const selectSection:StudioRuntime['selectSection']=(...args)=>scope.selectSection(...args);
  const iconMarkup:StudioRuntime['iconMarkup']=(...args)=>scope.iconMarkup(...args);
  const icon:StudioRuntime['icon']=(...args)=>scope.icon(...args);
  const narrow:StudioRuntime['narrow']=(...args)=>scope.narrow(...args);
  const renderSectionPills:StudioRuntime['renderSectionPills']=(...args)=>scope.renderSectionPills(...args);
  const renderPianoRollTab:StudioRuntime['renderPianoRollTab']=(...args)=>scope.renderPianoRollTab(...args);
  const syncVinylActiveLine:StudioRuntime['syncVinylActiveLine']=(...args)=>scope.syncVinylActiveLine(...args);
  const byId = ((id:string)=>scope.byId(id)) as StudioRuntime['byId'];
  const barLength:StudioRuntime['barLength']=(...args)=>scope.barLength(...args);
  const paintSeek:StudioRuntime['paintSeek']=(...args)=>scope.paintSeek(...args);
  let _copilotEventSource:EventSource|null = null;
  let _lastHandledEventSeq = 0;

  function reportUiFocus() {
    if (typeof global.EventSource !== "function") return;
    const pid = state.currentProject && !state.currentProject.isSandbox
      ? state.currentProject.project_id
      : "";
    apiRequest("/api/ui-focus", {
      method: "POST",
      body: {
        project_id: pid,
        active_section_id: state.activeSectionId || "",
        // The co-pilot accepts the four legacy view names only.
        active_tab: ["wish", "mix"].includes(state.activeTab) ? "structure" : state.activeTab || "structure",
      },
    })
      .then((res) => {
        if (pid && state.currentProject?.project_id === pid && typeof res?.undo_depth === "number") {
          state.undoDepth = res.undo_depth;
          updateCopilotUndoButton();
        }
      })
      .catch(() => {});
  }

  function updateHistoryControls() {
    const project = state.currentProject;
    const pending = Boolean(_saveQueue.dirty || _saveQueue.patch || _saveQueue.inFlightPatch);
    const inactive = !project || project.isSandbox || state.busy;
    const undo = byId("btn-undo");
    const redo = byId("btn-redo");
    if (undo) undo.disabled = inactive || (!pending && project.undo_depth === 0);
    if (redo) redo.disabled = inactive || pending || project.redo_depth === 0;
  }

  function updateCopilotUndoButton() {
    updateHistoryControls();
    const undoBtn = byId("btn-copilot-undo");
    if (!undoBtn) return;
    undoBtn.disabled = state.undoDepth <= 0;
    undoBtn.textContent = state.undoDepth > 0
      ? `${t("copilotUndoBtn")} (${state.undoDepth})`
      : t("copilotUndoBtn");
  }

  function showCopilotLiveBar(summaryText:string,undoDepth:number|null = null) {
    if (typeof undoDepth === "number") {
      state.undoDepth = Math.max(0, undoDepth);
    }
    if (summaryText) {
      state.lastCopilotSummary = summaryText;
    }
    const bar = byId("copilot-live-bar");
    const sumEl = byId("copilot-live-summary");
    if (sumEl && state.lastCopilotSummary) {
      sumEl.textContent = state.lastCopilotSummary;
    }
    updateCopilotUndoButton();
    if (bar) bar.hidden = false;
  }

  function pulseCopilotHighlight(evt:WireRecord) {
    if (!evt) return;
    global.requestAnimationFrame(() => {
      if (evt.highlight_section_id) {
        const card = document.querySelector?.<HTMLElement>(`.section-card[data-section-id="${CSS && CSS.escape ? CSS.escape(evt.highlight_section_id) : evt.highlight_section_id}"]`);
        if (card) {
          card.classList.remove("copilot-highlight-pulse");
          void card.offsetWidth;
          card.classList.add("copilot-highlight-pulse");
          if (typeof card.scrollIntoView === "function") {
            card.scrollIntoView({ behavior: "smooth", block: "nearest" });
          }
        }
      }
      if (evt.highlight_track) {
        const strip = document.querySelector?.<HTMLElement>(`.mixer-strip[data-track="${CSS && CSS.escape ? CSS.escape(evt.highlight_track) : evt.highlight_track}"]`);
        if (strip) {
          strip.classList.remove("copilot-highlight-pulse");
          void strip.offsetWidth;
          strip.classList.add("copilot-highlight-pulse");
          if (typeof strip.scrollIntoView === "function") {
            strip.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "nearest" });
          }
        }
      }
    });
  }

  function toggleWishDock(forceState:boolean|null = null) {
    const next = typeof forceState === "boolean" ? forceState : !state.dockCollapsed;
    state.dockCollapsed = next;
    const shell = byId("daw-shell");
    if (shell) shell.classList.toggle("dock-collapsed", next);
    const btn = byId("btn-toggle-wish-dock");
    btn?.classList.toggle("active", !next);
    btn?.setAttribute?.("aria-expanded", String(!next));
    const lbl = byId("toggle-dock-label");
    if (lbl) lbl.textContent = next ? t("expandDockBtn") : t("toggleDockBtn");
    global.requestAnimationFrame(() => {
      drawXyPad();
      if (state.activeTab === "pianoroll") drawPianoRoll();
    });
    emitChange("dock");
  }

  function setAutoAudition(flag:boolean|null = null) {
    state.autoAudition = typeof flag === "boolean" ? flag : !state.autoAudition;
    const btn = byId("btn-auto-audition");
    const icon = byId("auto-audition-icon");
    if (btn) btn.classList.toggle("active", state.autoAudition);
    if (icon) icon.innerHTML = iconMarkup(state.autoAudition ? "speaker" : "mute");
    emitChange("autoAudition");
  }

  async function directorCall(commandPayload:WireRecord,opts:WireRecord = {}) {
    if (!(await ensureSavedBeforeAction("导演编曲操作", opts))) {
      return { aborted: true, reason: "save_failed" };
    }
    const pid = await ensurePersistedProject();
    setBusy(true);
    try {
      const body = {
        source: "web_daw",
        expected_revision: state.currentProject?.revision,
        ...commandPayload,
        project_id: pid,
      };
      const res = await apiRequest("/api/director", { method: "POST", body });
      if (res?.live_event?.seq) {
        _lastHandledEventSeq = Math.max(_lastHandledEventSeq, Number(res.live_event.seq));
      }
      applyProjectResponse(res, false);
      showCopilotLiveBar(res.summary || "已更新编曲", res.undo_depth ?? state.undoDepth);
      if (res?.live_event?.highlight_section_id) {
        selectSection(res.live_event.highlight_section_id);
      }
      pulseCopilotHighlight(res.live_event);
      if (state.autoAudition && res?.live_event?.auto_audition) {
        if (res.live_event.highlight_track) {
          const tr = getBlueprint()?.tracks_mix?.find((x) => x.name === res.live_event.highlight_track);
          if (tr) auditionTrackInstrument(tr.name, tr.instrument, tr.role);
        } else if (res.live_event.highlight_section_id) {
          startPlayback(res.live_event.highlight_section_id);
        }
      }
      showToast(`${res.summary || "编曲已更新"}`, "success", 2400);
      return res;
    } catch (err) {
      showToast(err.message, "error");
      throw err;
    } finally {
      setBusy(false);
    }
  }

  async function undoLastCopilotEdit(redo = false) {
    if (state.busy || !state.currentProject || state.currentProject.isSandbox) return null;
    if (!await ensureSavedBeforeAction(redo ? "重做" : "撤回")) return null;
    const pid = state.currentProject.project_id;
    const myGen = scope._viewGen;
    stopPlayback();
    setBusy(true);
    try {
      const res = await apiRequest(`/api/projects/${encodeURIComponent(pid)}/${redo ? "redo" : "undo"}?expected_revision=${state.currentProject.revision}`, {
        method: "POST",
        body: {},
      });
      if (myGen !== scope._viewGen || state.currentProject?.project_id !== pid) return res;
      if (res?.live_event?.seq) {
        _lastHandledEventSeq = Math.max(_lastHandledEventSeq, Number(res.live_event.seq));
      }
      applyProjectResponse(res, false);
      showCopilotLiveBar(res.summary || "已撤回上一步修改", res.undo_depth ?? 0);
      showToast(`${res.summary || "已撤回上一步修改"}`, "info", 2200);
      return res;
    } catch (err) {
      showToast(err.message, "warn");
      return null;
    } finally {
      setBusy(false);
    }
  }

  async function handleLiveCoPilotEvent(evt:WireRecord) {
    if (!evt || typeof evt !== "object") return;
    if (typeof evt.seq === "number") {
      if (evt.seq <= _lastHandledEventSeq) return;
      _lastHandledEventSeq = evt.seq;
    }
    if (evt.type === "connected") {
      reportUiFocus();
      return;
    }
    if (!["wish_created", "copilot_action", "copilot_undo"].includes(evt.type)) return;

    showCopilotLiveBar(evt.summary || "agy 已同步编曲", evt.undo_depth ?? state.undoDepth);

    // Auto-collapse left wish dock on narrow split-screen right panes (<= 1120px) so timeline + mixer show immediately
    if (evt.type === "copilot_action" && Number(global.innerWidth || 1440) <= 1120 && !state.dockCollapsed) {
      toggleWishDock(true);
    }

    if (evt.project_id && !getPendingSaveState().dirty) {
      try {
        if (evt.type === "wish_created") {
          await refreshProjectsList();
        }
        const projRes = await apiRequest(`/api/projects/${encodeURIComponent(evt.project_id)}`);
        applyProjectResponse(projRes, evt.type === "wish_created");
        populateProjectsSelect();
      } catch (_e) {}
    }

    if (evt.focus_tab && ["structure", "lyrics", "pianoroll", "preview"].includes(evt.focus_tab)) {
      selectTab(evt.focus_tab);
    }
    if (evt.highlight_section_id) {
      selectSection(evt.highlight_section_id);
    }
    pulseCopilotHighlight(evt);

    if (state.autoAudition && evt.auto_audition && evt.type === "copilot_action") {
      if (evt.highlight_track) {
        const tr = getBlueprint()?.tracks_mix?.find((x) => x.name === evt.highlight_track);
        if (tr) auditionTrackInstrument(tr.name, tr.instrument, tr.role);
      } else if (evt.highlight_section_id) {
        startPlayback(evt.highlight_section_id);
      }
    }
  }

  function initLiveCoPilotStream() {
    if (typeof global.EventSource !== "function") return;
    if (_copilotEventSource) {
      try {
        _copilotEventSource.close();
      } catch (_e) {}
    }
    try {
      const es = new global.EventSource("/api/live-events");
      es.onmessage = (msg) => {
        try {
          const evt = JSON.parse(msg.data);
          handleLiveCoPilotEvent(evt);
        } catch (_e) {}
      };
      _copilotEventSource = es;
    } catch (_e) {}
  }

  // Timecode uses the current blueprint and the shared playback bar-length port.
  function formatTimecode(globalBeat:number) {
    const b = Math.max(0, Number(globalBeat || 0));
    const bar = Math.floor(b / barLength()) + 1;
    const compound = getBlueprint()?.time_sig === "6/8";
    const beatInBar = Math.floor((b % barLength()) * (compound ? 2 : 1)) + 1;
    const step = Math.floor((b * 4) % (compound ? 2 : 4)) + 1;
    return `${String(bar).padStart(2, "0")}:${beatInBar}:${step}`;
  }

  function handleSequencerTick(tick:SequencerTick) {
    const changed = tick.sectionId !== state.transport.playingSectionId;
    state.transport.globalBeat = tick.globalBeat;
    if (changed && !scope.rollDrag.mode && state.activeTab === "pianoroll" && document.activeElement !== byId("musepattern-input")) {
      state.activeSectionId = tick.sectionId;
      renderSectionPills();
      renderPianoRollTab();
      document.querySelector?.("#roll-section-pills .active")?.scrollIntoView?.({behavior:"smooth",block:"nearest",inline:"nearest"});
    }
    const active = getBlueprint()?.sections?.find(s => s.id === tick.sectionId);
    paintSeek(tick.globalBeat*60 / (getBlueprint()?.bpm || 108));
    state.transport.totalBeats = tick.totalBeats;
    state.transport.playingSectionId = tick.sectionId;
    state.transport.sectionBeat = tick.sectionBeat;
    state.transport.stepInBar = tick.stepInBar;
    state.transport.activeChordSymbol = tick.chordSymbol || "";

    const tcEl = byId("transport-timecode");
    if (tcEl) tcEl.textContent = formatTimecode(tick.globalBeat);

    const chordPill = byId("vinyl-chord-pill");
    if (chordPill && tick.chordSymbol) chordPill.textContent = tick.chordSymbol;

    // Highlight active section card & active chord block
    document.querySelectorAll<HTMLElement>(".section-card").forEach((el) => {
      const playing = el.dataset.sectionId === tick.sectionId;
      el.classList.toggle("playing-now", playing);
      if (playing && active) {
        el.style?.setProperty?.("--sweep", (100*tick.sectionBeat/(active.bars*barLength()))+"%");
        if (changed && state.activeTab === "structure") el.scrollIntoView?.({behavior:"smooth",block:"nearest"});
      }
    });
    document.querySelectorAll<HTMLElement>(".chord-block").forEach((el) => {
      const isMatch =
        el.dataset.sectionId === tick.sectionId && Number(el.dataset.bar) === tick.barInSection;
      el.classList.toggle("playing-chord", isMatch);
    });

    // Drum matrix step cursor
    document.querySelectorAll<HTMLElement>(".drum-pad.step-cursor").forEach((el) => el.classList.remove("step-cursor"));
    if (tick.sectionId === state.activeSectionId && tick.stepInBar >= 0) {
      document.querySelectorAll<HTMLElement>(`.drum-pad[data-step="${tick.stepInBar}"]`).forEach((el) => {
        el.classList.add("step-cursor");
      });
    }

    // Highlight vinyl lyric line
    syncVinylActiveLine(tick.sectionId, tick.sectionBeat);

    // Piano roll live playhead redraw
    if (state.activeTab === "pianoroll") {
      drawPianoRoll();
    }
  }

  function startPlayback(sectionId:string|null = null,seconds = 0) {
    const bp = getBlueprint();
    if (!bp) return;

    if (state.transport.playSource === "wav" && !sectionId) {
      const audioEl = byId("rendered-audio");
      if (state.artifactUrls.master_wav && audioEl) {
        synth.stop();
        const a=byId("compare-audio");
        synth.attachMediaElement(audioEl,a);
        if(a?.dataset?.reference && synth.mixA){
          a.currentTime=seconds;
          a.loop=Boolean(state.transport.loop || bp.game_loop_mode);
          a?.play?.()?.catch(()=>compareMix(false));
        }
        audioEl.loop = Boolean(state.transport.loop || bp.game_loop_mode);
        audioEl.currentTime = seconds;
        audioEl.play().catch((err) => {
          if (err.name === "AbortError") return;
          state.transport.playing = false;
          updateTransportUI();
          showToast(err.message,"warn");
        });
        state.transport.playing = true;
        updateTransportUI();
        return;
      }
      showToast("No rendered WAV yet — falling back to instant WebAudio synth.", "info", 2200);
      state.transport.playSource = "synth";
    }

    const audioEl = byId("rendered-audio");
    if (audioEl && !audioEl.paused) audioEl.pause();
    byId("compare-audio")?.pause?.();

    state.transport.playing = true;
    updateTransportUI();
    synth.play(bp, {
      sectionId,
      startBeat: seconds*bp.bpm/60,
      loop: Boolean(state.transport.loop || bp.game_loop_mode),
      onTick: handleSequencerTick,
      onEnded: () => {
        state.transport.playing = false;
        state.transport.stepInBar = -1;
        updateTransportUI();
      },
    });
  }

  function compareMix(useA:boolean){
    const ab=byId("btn-ab-compare");
    if(!ab) return;
    ab?.setAttribute?.("aria-pressed",String(useA));
    ab?.classList?.toggle("active",useA);
    ab.textContent=useA?"A / b":"A/B";
    const now=synth.ctx?.currentTime||0;
    synth.mixA?.gain?.setTargetAtTime(useA?1:0,now,.004);
    synth.mixB?.gain?.setTargetAtTime(useA?0:1,now,.004);
  }

  function stopPlayback() {
    byId("compare-audio")?.pause?.();
    synth.stop();
    const audioEl = byId("rendered-audio");
    if (audioEl) {
      audioEl.pause();
      try {
        audioEl.currentTime = 0;
      } catch (_e) {}
    }
    state.transport.playing = false;
    state.transport.globalBeat = 0;
    paintSeek(0);
    state.transport.playingSectionId = null;
    state.transport.stepInBar = -1;

    const tcEl = byId("transport-timecode");
    if (tcEl) tcEl.textContent = "01:1:1";
    document.querySelectorAll<HTMLElement>(".section-card.playing-now").forEach((el) => el.classList.remove("playing-now"));
    document.querySelectorAll<HTMLElement>(".chord-block.playing-chord").forEach((el) => el.classList.remove("playing-chord"));
    document.querySelectorAll<HTMLElement>(".drum-pad.step-cursor").forEach((el) => el.classList.remove("step-cursor"));
    updateTransportUI();
    if (state.activeTab === "pianoroll") drawPianoRoll();
  }

  function updateTransportUI() {
    const playBtn = byId("btn-play");
    const iconPlay = byId("icon-play");
    const iconPause = byId("icon-pause");
    if (playBtn) playBtn.classList.toggle("playing", state.transport.playing);
    iconPlay?.toggleAttribute?.("hidden", state.transport.playing);
    iconPause?.toggleAttribute?.("hidden", !state.transport.playing);

    const loopBtn = byId("btn-loop");
    if (loopBtn) loopBtn.classList.toggle("active", state.transport.loop);

    const srcBtn = byId("btn-play-source");
    const srcLabel = byId("play-source-label");
    if (srcBtn) srcBtn.classList.toggle("wav-mode", state.transport.playSource === "wav");
    if (srcLabel) srcLabel.textContent = state.transport.playSource === "wav" ? "Master WAV" : "WebAudio";

    const disc = byId("vinyl-disc");
    const arm = byId("vinyl-tonearm");
    if (disc) disc.classList.toggle("spinning", state.transport.playing);
    if (arm) arm.classList.toggle("engaged", state.transport.playing);
  }
  return {reportUiFocus, updateHistoryControls, updateCopilotUndoButton, toggleWishDock, setAutoAudition, directorCall, undoLastCopilotEdit, initLiveCoPilotStream, handleSequencerTick, startPlayback, compareMix, stopPlayback, updateTransportUI};
}
