import type { StudioRuntime } from '../runtime.js';
import type { InteractionPorts } from './ports.js';

export function installEvents(scope: StudioRuntime): Pick<InteractionPorts, "bindAllEvents"> {
  const { global, state, synth, humRecorder, _saveQueue } = scope;
  const {document} = global;
  const {byId} = scope;
  const t = (...args: Parameters<StudioRuntime["t"]>) => scope.t(...args);
  const getBlueprint = (...args: Parameters<StudioRuntime["getBlueprint"]>) => scope.getBlueprint(...args);
  const setBusy = (...args: Parameters<StudioRuntime["setBusy"]>) => scope.setBusy(...args);
  const showToast = (...args: Parameters<StudioRuntime["showToast"]>) => scope.showToast(...args);
  const apiRequest = (...args: Parameters<StudioRuntime["apiRequest"]>) => scope.apiRequest(...args);
  const ensurePersistedProject = (...args: Parameters<StudioRuntime["ensurePersistedProject"]>) => scope.ensurePersistedProject(...args);
  const setAllConflictChoices = (...args: Parameters<StudioRuntime["setAllConflictChoices"]>) => scope.setAllConflictChoices(...args);
  const inspectSaveConflict = (...args: Parameters<StudioRuntime["inspectSaveConflict"]>) => scope.inspectSaveConflict(...args);
  const openConflictModal = (...args: Parameters<StudioRuntime["openConflictModal"]>) => scope.openConflictModal(...args);
  const resolveSaveConflict = (...args: Parameters<StudioRuntime["resolveSaveConflict"]>) => scope.resolveSaveConflict(...args);
  const discardConflictAndReload = (...args: Parameters<StudioRuntime["discardConflictAndReload"]>) => scope.discardConflictAndReload(...args);
  const flushBlueprintSave = (...args: Parameters<StudioRuntime["flushBlueprintSave"]>) => scope.flushBlueprintSave(...args);
  const scheduleBlueprintSave = (...args: Parameters<StudioRuntime["scheduleBlueprintSave"]>) => scope.scheduleBlueprintSave(...args);
  const applyProjectResponse = (...args: Parameters<StudioRuntime["applyProjectResponse"]>) => scope.applyProjectResponse(...args);
  const selectProject = (...args: Parameters<StudioRuntime["selectProject"]>) => scope.selectProject(...args);
  const deleteCurrentProject = (...args: Parameters<StudioRuntime["deleteCurrentProject"]>) => scope.deleteCurrentProject(...args);
  const submitWish = (...args: Parameters<StudioRuntime["submitWish"]>) => scope.submitWish(...args);
  const rewishSection = (...args: Parameters<StudioRuntime["rewishSection"]>) => scope.rewishSection(...args);
  const rerollTrack = (...args: Parameters<StudioRuntime["rerollTrack"]>) => scope.rerollTrack(...args);
  const toggleWishDock = (...args: Parameters<StudioRuntime["toggleWishDock"]>) => scope.toggleWishDock(...args);
  const setAutoAudition = (...args: Parameters<StudioRuntime["setAutoAudition"]>) => scope.setAutoAudition(...args);
  const directorCall = (...args: Parameters<StudioRuntime["directorCall"]>) => scope.directorCall(...args);
  const undoLastCopilotEdit = (...args: Parameters<StudioRuntime["undoLastCopilotEdit"]>) => scope.undoLastCopilotEdit(...args);
  const runProsodyFix = (...args: Parameters<StudioRuntime["runProsodyFix"]>) => scope.runProsodyFix(...args);
  const syncPatternDsl = (...args: Parameters<StudioRuntime["syncPatternDsl"]>) => scope.syncPatternDsl(...args);
  const renderAudio = (...args: Parameters<StudioRuntime["renderAudio"]>) => scope.renderAudio(...args);
  const exportBundle = (...args: Parameters<StudioRuntime["exportBundle"]>) => scope.exportBundle(...args);
  const uploadStyleDnaFiles = (...args: Parameters<StudioRuntime["uploadStyleDnaFiles"]>) => scope.uploadStyleDnaFiles(...args);
  const submitHumWavBlob = (...args: Parameters<StudioRuntime["submitHumWavBlob"]>) => scope.submitHumWavBlob(...args);
  const startPlayback = (...args: Parameters<StudioRuntime["startPlayback"]>) => scope.startPlayback(...args);
  const stopPlayback = (...args: Parameters<StudioRuntime["stopPlayback"]>) => scope.stopPlayback(...args);
  const updateTransportUI = (...args: Parameters<StudioRuntime["updateTransportUI"]>) => scope.updateTransportUI(...args);
  const drawXyPad = (...args: Parameters<StudioRuntime["drawXyPad"]>) => scope.drawXyPad(...args);
  const drawPianoRoll = (...args: Parameters<StudioRuntime["drawPianoRoll"]>) => scope.drawPianoRoll(...args);
  const renderTopBarState = (...args: Parameters<StudioRuntime["renderTopBarState"]>) => scope.renderTopBarState(...args);
  const renderStylePullSheet = (...args: Parameters<StudioRuntime["renderStylePullSheet"]>) => scope.renderStylePullSheet(...args);
  const renderPianoRollTab = (...args: Parameters<StudioRuntime["renderPianoRollTab"]>) => scope.renderPianoRollTab(...args);
  const engrave = (...args: Parameters<StudioRuntime["engrave"]>) => scope.engrave(...args);
  const renderPreviewTab = (...args: Parameters<StudioRuntime["renderPreviewTab"]>) => scope.renderPreviewTab(...args);
  const openModal = (...args: Parameters<StudioRuntime["openModal"]>) => scope.openModal(...args);
  const closeModal = (...args: Parameters<StudioRuntime["closeModal"]>) => scope.closeModal(...args);
  const openPlusBridgeModal = (...args: Parameters<StudioRuntime["openPlusBridgeModal"]>) => scope.openPlusBridgeModal(...args);
  const openEnginesModal = (...args: Parameters<StudioRuntime["openEnginesModal"]>) => scope.openEnginesModal(...args);
  const refreshEnginesModalContent = (...args: Parameters<StudioRuntime["refreshEnginesModalContent"]>) => scope.refreshEnginesModalContent(...args);
  const selectTab = (...args: Parameters<StudioRuntime["selectTab"]>) => scope.selectTab(...args);
  const setUiLang = (...args: Parameters<StudioRuntime["setUiLang"]>) => scope.setUiLang(...args);
  const editToken = (...args: Parameters<StudioRuntime["editToken"]>) => scope.editToken(...args);
  const setupStudioTools = (...args: Parameters<StudioRuntime["setupStudioTools"]>) => scope.setupStudioTools(...args);

  function bindAllEvents() {
    setupStudioTools();
    // UI Language Switcher
    document.querySelectorAll<HTMLElement>(".lang-btn").forEach((btn) => {
      btn.addEventListener("click", () => setUiLang(btn.dataset.lang));
    });

    // Tabs
    document.querySelectorAll<HTMLElement>(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => selectTab(btn.dataset.tab));
    });

    // Project Selector & Delete
    byId("project-select")?.addEventListener("change", (ev) => {
      selectProject((ev.target as HTMLInputElement).value);
    });
    byId("btn-delete-project")?.addEventListener("click", () => {
      const status = byId("btn-save-status");
      const save = status && !status.hidden ? status.textContent.trim() : "无待保存提示";
      const title = byId("project-select")?.title || state.currentProject?.project_id;
      if (state.currentProject?.isSandbox || global.confirm(
        `删除「${title}」？（${save}）\n此操作无法撤销。如需保留，请取消后先克隆工程。`
      )) deleteCurrentProject();
    });

    // Global BPM / Key / Scale
    byId("global-bpm")?.addEventListener("change", (ev) => {
      const bpm = Math.max(48, Math.min(220, Math.round(Number((ev.target as HTMLInputElement).value || 108))));
      (ev.target as HTMLInputElement).value = String(bpm);
      const bp = getBlueprint();
      if (bp) {
        bp.bpm = bpm;
        synth.setBlueprint(bp);
        renderTopBarState();
        renderPreviewTab();
        scheduleBlueprintSave({ bpm });
      }
    });
    byId("global-key")?.addEventListener("change", (ev) => {
      const bp = getBlueprint();
      if (bp) {
        bp.key_root = (ev.target as HTMLInputElement).value;
        drawPianoRoll();
        renderPreviewTab();
        scheduleBlueprintSave({ key_root: bp.key_root });
      }
    });
    byId("global-scale")?.addEventListener("change", (ev) => {
      const bp = getBlueprint();
      if (bp) {
        bp.scale_mode = (ev.target as HTMLInputElement).value;
        drawPianoRoll();
        renderPreviewTab();
        scheduleBlueprintSave({ scale_mode: bp.scale_mode });
      }
    });

    // Transport Controls
    byId("btn-play")?.addEventListener("click", () => {
      if (state.transport.playing) stopPlayback();
      else startPlayback(null);
    });
    byId("btn-stop")?.addEventListener("click", stopPlayback);
    byId("btn-loop")?.addEventListener("click", () => {
      state.transport.loop = !state.transport.loop;
      synth.loop = state.transport.loop;
      const wav = byId("rendered-audio");
      if (wav) wav.loop = state.transport.loop || getBlueprint()?.game_loop_mode;
      const other=byId("compare-audio");
      if(other) other.loop=Boolean(wav?.loop);
      updateTransportUI();
    });
    byId("btn-play-source")?.addEventListener("click", () => {
      stopPlayback();
      state.transport.playSource = state.transport.playSource === "synth" ? "wav" : "synth";
      updateTransportUI();
    });

    // Rendered audio ended event
    byId("rendered-audio")?.addEventListener("ended", () => {
      byId("compare-audio")?.pause?.();
      state.transport.playing = false;
      updateTransportUI();
    });

    // Spacebar Transport Shortcut (ignore when typing in inputs/textareas)
    document.addEventListener("keydown", (ev) => {
      const tag = ((ev.target as HTMLInputElement)?.tagName || "").toUpperCase();
      if (tag === "BUTTON" && ev.code === "Space") return;
      if ((ev.target as HTMLInputElement)?.isContentEditable) return;
      if ((ev.ctrlKey || ev.metaKey) && /^(z|y)$/i.test(ev.key) &&
          tag !== "TEXTAREA" && !(tag === "INPUT" && (ev.target as HTMLInputElement).type !== "range")) {
        ev.preventDefault();
        if (!ev.repeat) undoLastCopilotEdit(ev.shiftKey || ev.key.toLowerCase() === "y");
        return;
      }
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (ev.code === "Space") {
        ev.preventDefault();
        if (state.transport.playing) stopPlayback();
        else startPlayback(null);
      } else if (ev.key === "Escape") {
        document.querySelectorAll<HTMLElement>(".modal-backdrop").forEach((m) => (m.hidden = true));
      }
    });

    // Top Bar Capsules
    byId("btn-save-status")?.addEventListener("click", () => {
      if (_saveQueue.conflict || _saveQueue.lastStatus === "conflict") {
        openConflictModal({ refresh: true });
      } else {
        flushBlueprintSave();
      }
    });
    byId("btn-toggle-wish-dock")?.addEventListener("click", () => toggleWishDock());
    byId("btn-auto-audition")?.addEventListener("click", () => setAutoAudition());
    byId("btn-copilot-undo")?.addEventListener("click", () => undoLastCopilotEdit());
    byId("btn-copilot-dismiss")?.addEventListener("click", () => {
      const bar = byId("copilot-live-bar");
      if (bar) bar.hidden = true;
    });
    byId("btn-add-section")?.addEventListener("click", () => {
      const kind = byId("add-section-kind")?.value || "Chorus";
      directorCall({
        action: "add_section",
        kind,
        after_section_id: state.activeSectionId || null,
      });
    });
    byId("btn-expand-epic")?.addEventListener("click", () => {
      directorCall({
        action: "change_form",
        form_preset: "epic_5m30s",
      });
    });
    byId("btn-engine-capsule")?.addEventListener("click", openEnginesModal);
    byId("btn-game-loop")?.addEventListener("click", () => {
      const bp = getBlueprint();
      if (!bp) return;
      bp.game_loop_mode = !bp.game_loop_mode;
      renderTopBarState();
      scheduleBlueprintSave({ game_loop_mode: bp.game_loop_mode });
      showToast(bp.game_loop_mode ? "∞ Game Seamless Loop ON" : "Game Loop OFF", "info", 1800);
    });
    byId("btn-plus-bridge")?.addEventListener("click", openPlusBridgeModal);
    byId("btn-export-bundle")?.addEventListener("click", () => exportBundle({ create_zip: true }).catch(() => {}));

    // Left Dock: Wish Composer & Quick Chips
    document.querySelectorAll<HTMLElement>("#wish-quick-chips .chip-btn").forEach((chip) => {
      chip.addEventListener("click", () => {
        const wEl = byId("wish-input");
        const pEl = byId("wish-pack");
        const lEl = byId("wish-lang");
        if (wEl) wEl.value = chip.dataset.wish || "";
        if (pEl && chip.dataset.pack) pEl.value = chip.dataset.pack;
        if (lEl && chip.dataset.lang) lEl.value = chip.dataset.lang;
      });
    });
    byId("btn-submit-wish")?.addEventListener("click", () => submitWish());

    // Left Dock: Style DNA Dropzone
    const dropzone = byId("style-dropzone");
    const styleInput = byId("style-file-input");
    dropzone?.addEventListener("click", () => styleInput?.click());
    dropzone?.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        styleInput?.click();
      }
    });
    dropzone?.addEventListener("dragover", (ev) => {
      ev.preventDefault();
      dropzone.classList.add("dragover");
    });
    dropzone?.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
    dropzone?.addEventListener("drop", (ev) => {
      ev.preventDefault();
      dropzone.classList.remove("dragover");
      uploadStyleDnaFiles(ev.dataTransfer?.files);
    });
    styleInput?.addEventListener("change", (ev) => {
      uploadStyleDnaFiles((ev.target as HTMLInputElement).files);
      (ev.target as HTMLInputElement).value = "";
    });
    byId("persona-select")?.addEventListener("change", (ev) => {
      const dna = state.personas.find((p) => p.id === (ev.target as HTMLInputElement).value);
      renderStylePullSheet(dna || null);
    });

    // Left Dock: Hum-to-Song Mic & WAV Upload
    const humBtn = byId("btn-hum-record");
    const humLabel = byId("hum-rec-label");
    const humStatus = byId("hum-status-text");
    const humFill = byId("hum-meter-fill");
    humBtn?.addEventListener("click", async () => {
      if (!humRecorder.isRecording) {
        try {
          await humRecorder.start((lvl) => {
            if (humFill) humFill.style.width = `${Math.round(lvl * 100)}%`;
          });
          humBtn.classList.add("recording");
          if (humLabel) humLabel.textContent = t("humRecStop");
          if (humStatus) humStatus.textContent = t("humRecording");
        } catch (err) {
          showToast(`Mic unavailable (${err.message}). You can upload a .wav file instead!`, "warn", 4200);
        }
      } else {
        humBtn.classList.remove("recording");
        if (humLabel) humLabel.textContent = t("humRecStart");
        if (humStatus) humStatus.textContent = t("humReady");
        if (humFill) humFill.style.width = "0%";
        const wavBlob = await humRecorder.stop();
        if (wavBlob && wavBlob.size > 200) {
          await submitHumWavBlob(wavBlob, "mic_hum.wav");
        } else {
          showToast("Recording too short — please hum for at least 1.5 seconds.", "warn");
        }
      }
    });
    byId("hum-file-input")?.addEventListener("change", async (ev) => {
      const f = (ev.target as HTMLInputElement).files?.[0];
      if (f) await submitHumWavBlob(f, f.name);
      (ev.target as HTMLInputElement).value = "";
    });

    // Tab 2: Lyrics & Prosody Buttons
    function collectEditedLyricsLines() {
      return Array.from(document.querySelectorAll<HTMLInputElement>("#lyrics-lines-list .lyric-line-input"))
        .map((inp) => inp.value.trim())
        .filter(Boolean);
    }
    byId("btn-prosody-audit")?.addEventListener("click", () => {
      runProsodyFix(state.activeSectionId, false, collectEditedLyricsLines());
    });
    byId("btn-prosody-fix")?.addEventListener("click", () => {
      runProsodyFix(state.activeSectionId, true, collectEditedLyricsLines());
    });
    byId("btn-save-lyrics")?.addEventListener("click", () => {
      runProsodyFix(state.activeSectionId, false, collectEditedLyricsLines());
    });

    // Tab 3: Piano Roll Layers, DSL Sync & Drum Reroll
    document.querySelectorAll<HTMLElement>("#roll-layer-switch .layer-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.rollLayer = btn.dataset.layer;
        renderPianoRollTab();
      });
    });
    byId("btn-play-section")?.addEventListener("click", () => {
      startPlayback(state.activeSectionId);
    });
    byId("btn-dsl-to-notes")?.addEventListener("click", () => {
      syncPatternDsl(state.activeSectionId, "dsl_to_notes");
    });
    byId("btn-notes-to-dsl")?.addEventListener("click", () => {
      syncPatternDsl(state.activeSectionId, "notes_to_dsl");
    });
    byId("btn-reroll-drums-inline")?.addEventListener("click", () => {
      rerollTrack("drums", state.activeSectionId);
    });

    byId("sheet-mode")?.addEventListener("change",()=>engrave());
    byId("live-leadsheet-paper")?.addEventListener("click",e=>{
      const el=(e?.target as Element | null)?.closest?.<HTMLElement | SVGElement>("[data-token]");
      const sec=getBlueprint()?.sections?.[el?.dataset?.section];
      const tok=sec?.lyric_tokens?.[el?.dataset?.token];
      if(tok && !sec?.locked) editToken(tok);
    });
    byId("btn-print-leadsheet")?.addEventListener("click",()=>engrave(true));
    const providerRequest=async (op,body={})=>{
      const result=byId("provider-result");
      try {
        const data=await apiRequest("/api/engines/providers"+op,{method:"POST",body});
        const msg=op?(data?.ok?(op==="/shutdown"?"已发出释放请求":"连接正常 · "+data.ms+" ms"):"探测失败"):"配置已保存";
        if(result) result.textContent=msg;
        showToast(msg,"info");
        if(!op) await refreshEnginesModalContent();
        return true;
      } catch(err) { showToast(err.message,"warn"); return false; }
    };
    byId("apply-tier")?.addEventListener("click",async()=>{
      const tier=Number(byId("engine-tier")?.value??-1);
      const effective=tier<0?state.enginesStatus?.recommended_tier:tier;
      if(await providerRequest("",{tier}) && state.currentProject){
        const mode=["symbolic_whitebox","cosyvoice_2","ace_step_1_5"][effective]||"symbolic_whitebox";
        state.currentProject.engine_mode=mode;
        scheduleBlueprintSave({engine_mode:mode});
        refreshEnginesModalContent(true);
      }
    });
    byId("provider-save")?.addEventListener("click",async()=>{
      const fields={};
      for(const k of ["gpu_url","gpu_token","llm_url","llm_key","llm_model"] as const){
        const input=byId(k);
        if(input?.value?.trim()) {fields[k]=input.value.trim();input.value="";}
      }
      await providerRequest("",fields);
    });
    byId("provider-panel")?.querySelectorAll?.<HTMLButtonElement>("[data-probe]")?.forEach(button=>
      button?.addEventListener("click",()=>{
        const op=button?.dataset?.probe;
        if(op!=="shutdown"||global.confirm?.("释放远程运行时会结束当前任务，确认继续？")) providerRequest("/"+op);
      }));
    byId("btn-open-vinyl")?.addEventListener("click", async () => {
      if (state.artifactUrls.lyric_card_html) {
        global.open(state.artifactUrls.lyric_card_html, "_blank", "noopener");
      } else {
        const res = await exportBundle({ create_zip: true });
        if (res?.download_urls?.lyric_card_html) {
          global.open(res.download_urls.lyric_card_html, "_blank", "noopener");
        }
      }
    });
    byId("btn-copy-prompt-tags")?.addEventListener("click", async () => {
      const txt = getBlueprint()?.prompt_tags_export || "";
      try {
        await navigator.clipboard.writeText(txt);
        showToast("Prompt tags copied to clipboard!", "success", 2000);
      } catch (_e) {
        showToast(txt.slice(0, 80), "info", 3000);
      }
    });

    // Bottom Dock: Render + QA
    byId("btn-render-qa")?.addEventListener("click", () => renderAudio().catch(() => {}));

    // Modal Close Controls
    document.querySelectorAll<HTMLElement>("[data-close-modal]").forEach((btn) => {
      btn.addEventListener("click", () => closeModal(btn.dataset.closeModal));
    });
    document.querySelectorAll<HTMLElement>(".modal-backdrop").forEach((backdrop) => {
      backdrop.addEventListener("click", (ev) => {
        if (ev.target === backdrop) backdrop.hidden = true;
      });
    });

    // Modal: Plus Co-Producer Bridge
    byId("btn-plus-export")?.addEventListener("click", async () => {
      const pid = await ensurePersistedProject();
      const targetSec = byId("plus-section-select")?.value || null;
      const taskMode = byId("plus-task-mode")?.value || "english_idiomatic_lyrics_and_jazz_voicing";
      setBusy(true);
      try {
        const res = await apiRequest(`/api/projects/${encodeURIComponent(pid)}/plus-bridge`, {
          method: "POST",
          body: { action: "export", target_section_id: targetSec, task_mode: taskMode },
        });
        const wo = res.work_order || {};
        const out = byId("plus-export-output");
        const hint = byId("plus-effort-hint");
        if (out) out.value = wo.prompt_to_copy || "";
        if (hint) hint.textContent = `${wo.recommended_model || "ChatGPT Plus"} · ${wo.recommended_effort || ""}`;
        showToast("Plus Co-Producer work order generated!", "success");
      } catch (err) {
        showToast(err.message, "error");
      } finally {
        setBusy(false);
      }
    });

    byId("btn-plus-copy")?.addEventListener("click", async () => {
      const txt = byId("plus-export-output")?.value || "";
      if (!txt) return;
      try {
        await navigator.clipboard.writeText(txt);
        showToast("Work order prompt copied!", "success", 2000);
      } catch (_e) {
        showToast("Select and copy the prompt text manually.", "info");
      }
    });

    byId("btn-plus-import")?.addEventListener("click", async () => {
      const pid = await ensurePersistedProject();
      const raw = (byId("plus-import-input")?.value || "").trim();
      if (!raw) {
        showToast("Paste a JSON patch first.", "warn");
        return;
      }
      setBusy(true);
      try {
        const res = await apiRequest(`/api/projects/${encodeURIComponent(pid)}/plus-bridge`, {
          method: "POST",
          body: { action: "import", patch_payload: raw },
        });
        applyProjectResponse(res, false);
        const st = byId("plus-import-status");
        const ids = (res.updated_section_ids || []).join(", ") || "none";
        if (st) st.textContent = `Updated: ${ids} · Lint ${res.lyric_lint?.score ?? "—"}`;
        showToast(`Imported Plus patch (${ids})`, "success");
      } catch (err) {
        showToast(err.message, "error");
      } finally {
        setBusy(false);
      }
    });

    // Modal: Local Re-Wish
    document.querySelectorAll<HTMLElement>("#rewish-chips .chip-btn").forEach((chip) => {
      chip.addEventListener("click", () => {
        const inp = byId("rewish-instruction");
        if (inp) inp.value = chip.dataset.rewish || "";
      });
    });
    byId("rewish-energy-delta")?.addEventListener("input", (ev) => {
      const v = Number((ev.target as HTMLInputElement).value);
      const out = byId("rewish-energy-val");
      if (out) out.textContent = v === 0 ? "Auto" : `${v > 0 ? "+" : ""}${Math.round(v * 100)}%`;
    });
    byId("btn-confirm-rewish")?.addEventListener("click", async () => {
      const secId = state.rewishTargetSectionId;
      const inst = byId("rewish-instruction")?.value || "";
      const delta = Number(byId("rewish-energy-delta")?.value || 0);
      const chordsRaw = (byId("rewish-chords-input")?.value || "").trim();
      const lyricsRaw = (byId("rewish-lyrics-input")?.value || "").trim();
      const opts: { energy_delta?: number; new_chord_symbols?: string[]; new_lyrics_lines?: string[] } = {};
      if (delta !== 0) opts.energy_delta = delta;
      if (chordsRaw) {
        opts.new_chord_symbols = chordsRaw.split(/[,，\s]+/).map((x) => x.trim()).filter(Boolean);
      }
      if (lyricsRaw) {
        opts.new_lyrics_lines = lyricsRaw.split(/\r?\n/).map((x) => x.trim()).filter(Boolean);
      }
      await rewishSection(secId, inst, opts);
      closeModal("modal-rewish");
    });

    // Modal: Engines, Export & Save Conflict Resolver (P1-02)
    byId("engine-prefer-edge-tts")?.addEventListener("change", (ev) => {
      state.preferEdgeTts = Boolean((ev.target as HTMLInputElement).checked);
    });
    byId("engine-cover-strength")?.addEventListener("input", (ev) => {
      const val = Math.max(0, Math.min(1, Number((ev.target as HTMLInputElement).value || 0.68)));
      const out = byId("engine-cover-strength-val");
      if (out) out.textContent = `${Math.round(val * 100)}%`;
      const bp = getBlueprint();
      if (bp) bp.cover_strength = Number(val.toFixed(2));
    });
    byId("engine-cover-strength")?.addEventListener("change", (ev) => {
      const val = Number(Math.max(0, Math.min(1, Number((ev.target as HTMLInputElement).value || 0.68))).toFixed(2));
      const bp = getBlueprint();
      if (bp) {
        bp.cover_strength = val;
        scheduleBlueprintSave({ cover_strength: val });
      }
    });
    byId("btn-refresh-engines")?.addEventListener("click", () => refreshEnginesModalContent(false));
    byId("btn-rerun-export")?.addEventListener("click", () => exportBundle({ create_zip: true }));
    byId("btn-conflict-choose-local")?.addEventListener("click", () => setAllConflictChoices("local"));
    byId("btn-conflict-choose-server")?.addEventListener("click", () => setAllConflictChoices("server"));
    byId("btn-conflict-refresh")?.addEventListener("click", () =>
      inspectSaveConflict({ openModal: false, preserveChoices: true })
    );
    byId("btn-conflict-discard-local")?.addEventListener("click", () => discardConflictAndReload());
    byId("btn-conflict-apply")?.addEventListener("click", () => resolveSaveConflict());

    // Canvas Resize Handling
    global.addEventListener("resize", () => {
      drawXyPad();
      if (state.activeTab === "pianoroll") drawPianoRoll();
    });
  }

  return { bindAllEvents };
}
