// Migrated from 273b6ec frontend/studio.js:2487–2840.
import type {StudioRuntime} from './runtime.js';
import type {SaveOutcome,WireRecord} from './types.js';
import {_cloneJson,_isHttp409Error,_mergePatchPayload} from './save-context.js';
import {_buildConflictModel} from './conflict-model.js';
export function installSaves(scope:StudioRuntime):Pick<StudioRuntime,'discardPendingEdits'|'flushBlueprintSave'|'ensureSavedBeforeAction'|'scheduleBlueprintSave'|'applyProjectResponse'> {
  const {global, synth, state, _saveQueue} = scope;
  const emitChange:StudioRuntime['emitChange']=(...args)=>scope.emitChange(...args);
  const showToast:StudioRuntime['showToast']=(...args)=>scope.showToast(...args);
  const apiRequest:StudioRuntime['apiRequest']=(path,options)=>scope.apiRequest(path,options);
  const renderSaveStatusIndicator:StudioRuntime['renderSaveStatusIndicator']=(...args)=>scope.renderSaveStatusIndicator(...args);
  const renderConflictModal:StudioRuntime['renderConflictModal']=(...args)=>scope.renderConflictModal(...args);
  const inspectSaveConflict:StudioRuntime['inspectSaveConflict']=(...args)=>scope.inspectSaveConflict(...args);
  const openConflictModal:StudioRuntime['openConflictModal']=(...args)=>scope.openConflictModal(...args);
  const reportUiFocus:StudioRuntime['reportUiFocus']=(...args)=>scope.reportUiFocus(...args);
  const startPlayback:StudioRuntime['startPlayback']=(...args)=>scope.startPlayback(...args);
  const compareMix:StudioRuntime['compareMix']=(...args)=>scope.compareMix(...args);
  const renderAll:StudioRuntime['renderAll']=(...args)=>scope.renderAll(...args);
  const openModal:StudioRuntime['openModal']=(...args)=>scope.openModal(...args);
  const closeModal:StudioRuntime['closeModal']=(...args)=>scope.closeModal(...args);
  const byId = ((id:string)=>scope.byId(id)) as StudioRuntime['byId'];
  function discardPendingEdits() {
    scope._discardEpoch += 1;
    if (_saveQueue.timer) {
      global.clearTimeout(_saveQueue.timer);
      _saveQueue.timer = null;
    }
    _saveQueue.patch = null;
    _saveQueue.inFlightPatch = null;
    _saveQueue.postResolvePatch = null;
    _saveQueue.projectId = null;
    _saveQueue.activeVariant = null;
    _saveQueue.baseRevision = null;
    _saveQueue.baseSnapshot = null;
    _saveQueue.lastError = null;
    _saveQueue.lastStatus = "idle";
    _saveQueue.conflict = null;
    _saveQueue.dirty = false;
    closeModal("modal-save-conflict");
    renderSaveStatusIndicator();
  }

  async function flushBlueprintSave():Promise<SaveOutcome> {
    if (_saveQueue.timer) {
      global.clearTimeout(_saveQueue.timer);
      _saveQueue.timer = null;
    }
    if (_saveQueue.inFlight) {
      const prevRes = await _saveQueue.inFlight;
      if (!_saveQueue.patch && prevRes && !prevRes.ok) {
        return prevRes;
      }
    }
    if (!_saveQueue.patch || !_saveQueue.projectId) {
      return { ok: true, status: "noop", response: null };
    }

    const pid = _saveQueue.projectId;
    const expectedVariant = _saveQueue.activeVariant;
    const baseRev = Number.isInteger(_saveQueue.baseRevision)
      ? _saveQueue.baseRevision
      : (
          state.currentProject &&
          !state.currentProject.isSandbox &&
          state.currentProject.project_id === pid &&
          Number.isInteger(state.currentProject.revision)
            ? state.currentProject.revision
            : null
        );
    const baseSnap = _cloneJson(
      _saveQueue.baseSnapshot ||
        (scope._confirmedSnapshot && scope._confirmedSnapshot.project_id === pid ? scope._confirmedSnapshot : null)
    );
    const sentPatch = _cloneJson(_saveQueue.patch);
    const payload:WireRecord = { ...sentPatch };
    if (Number.isInteger(baseRev)) {
      payload.expected_revision = baseRev;
    }

    // Move queued patch into inFlightPatch so any edits typed during flight accumulate separately
    _saveQueue.inFlightPatch = sentPatch;
    _saveQueue.patch = null;
    _saveQueue.lastStatus = "saving";
    _saveQueue.dirty = true;

    const reqSeq = ++scope._saveSeq;
    const reqGen = scope._viewGen;
    const reqDiscardEpoch = scope._discardEpoch;

    const task = (async () => {
      let res;
      try {
        res = await apiRequest(`/api/projects/${encodeURIComponent(pid)}/blueprint`, {
          method: sentPatch.sections && scope._tokenPatch ? "PATCH" : "PUT",
          body: payload,
        });
      } catch (err) {
        const isConflict = _isHttp409Error(err);
        if (reqDiscardEpoch === scope._discardEpoch) {
          // Preserve unconfirmed edits and original target identity/revision/snapshot on any save failure or 409!
          _saveQueue.inFlightPatch = null;
          _saveQueue.projectId = pid;
          _saveQueue.activeVariant = expectedVariant;
          _saveQueue.baseRevision = baseRev;
          _saveQueue.baseSnapshot = baseSnap;
          _saveQueue.patch = _mergePatchPayload(sentPatch, _saveQueue.patch);
          _saveQueue.dirty = true;
          _saveQueue.lastError = err;
          _saveQueue.lastStatus = isConflict ? "conflict" : "failed";
        }
        let conflictSummary = null;
        if (isConflict && reqDiscardEpoch === scope._discardEpoch && reqGen === scope._viewGen) {
          conflictSummary = await inspectSaveConflict({
            errorDetail: String(err?.message || ""),
            openModal: true,
            silentOnFetchError: true,
            preserveChoices: true,
            fromFlush: true,
          });
        } else if (reqDiscardEpoch === scope._discardEpoch) {
          _saveQueue.conflict = null;
          renderSaveStatusIndicator();
        }
        if (reqDiscardEpoch === scope._discardEpoch && reqGen === scope._viewGen) {
          showToast(
            isConflict
              ? `保存冲突 (409)：外部已更新工程，未确认编辑已保留，请在冲突窗口中合并或选择保留版本`
              : `保存失败（${err.message}）：未确认编辑已保留，切换或导出前将再次确认`,
            "error",
            4500
          );
        }
        return {
          ok: false,
          status: isConflict ? "conflict" : "failed",
          error: err,
          preservedPatch: reqDiscardEpoch === scope._discardEpoch ? _cloneJson(_saveQueue.patch) : null,
          conflict: conflictSummary,
        };
      }

      // Keep the mix commit in the same save queue. Later edits rebase on its revision.
      const prior=res?.project?.render_manifests?.audio;
      if (prior?.dry_digest && reqGen===scope._viewGen && reqDiscardEpoch===scope._discardEpoch &&
          !_saveQueue.patch && Object.keys(sentPatch).every(k=>k==="tracks_mix" || k==="master_preset" || k==="automation_lanes")) {
        try {
          res=await apiRequest(`/api/projects/${encodeURIComponent(pid)}/render`,{
            method:"POST", body:{remix_revision:res.project.revision, engine_mode:prior.engine_mode,
              sample_rate:prior.sample_rate, prefer_edge_tts:Boolean(prior.prefer_edge_tts), fallback_to_whitebox:false}
          });
        } catch (err) {
          if(reqGen===scope._viewGen) showToast("已保存混音参数，母带未更新。"+err.message,"warn");
        }
      }
      if (reqDiscardEpoch === scope._discardEpoch) {
        _saveQueue.inFlightPatch = null;
        _saveQueue.lastError = null;
        _saveQueue.conflict = null;
      }
      const stillSameProject =
        state.currentProject &&
        !state.currentProject.isSandbox &&
        state.currentProject.project_id === pid;
      const stillSameView =
        reqGen === scope._viewGen &&
        (!expectedVariant || state.currentProject?.active_variant === expectedVariant);

      if (reqDiscardEpoch === scope._discardEpoch && _saveQueue.patch && _saveQueue.projectId === pid) {
        // Newer local edits accumulated while this save was in flight: advance base revision & snapshot without losing them
        if (res?.project?.revision) {
          scope._confirmedSnapshot = _cloneJson(res.project);
          _saveQueue.baseRevision = res.project.revision;
          _saveQueue.baseSnapshot = _cloneJson(res.project);
          if (stillSameProject && stillSameView) {
            state.currentProject.revision = res.project.revision;
          }
        }
        _saveQueue.lastStatus = "dirty";
        _saveQueue.dirty = true;
        renderSaveStatusIndicator();
        return { ok: true, status: "saved", response: res, hasMorePending: true };
      }

      if (reqDiscardEpoch === scope._discardEpoch) {
        _saveQueue.projectId = null;
        _saveQueue.activeVariant = null;
        _saveQueue.baseRevision = null;
        _saveQueue.baseSnapshot = null;
        _saveQueue.lastStatus = "idle";
        _saveQueue.conflict = null;
        _saveQueue.dirty = false;
        closeModal("modal-save-conflict");
      }

      if (stillSameProject && stillSameView && reqSeq === scope._saveSeq) {
        if (sentPatch.sections) scope._tokenPatch=false;
        applyProjectResponse(res, false);
        if(res?.g4) showToast("G4 · "+res.g4.score+" / 100",res.g4.passed?"success":"warn");
      }
      renderSaveStatusIndicator();
      return { ok: true, status: "saved", response: res };
    })();

    _saveQueue.inFlight = task;
    try {
      return await task;
    } finally {
      if (_saveQueue.inFlight === task) {
        _saveQueue.inFlight = null;
      }
    }
  }

  async function ensureSavedBeforeAction(actionLabel:string, opts:WireRecord = {}) {
    if (opts && opts.forceDiscard === true) {
      discardPendingEdits();
      return true;
    }
    if (_saveQueue.conflict && _saveQueue.patch) {
      showToast(
        `存在未处理的保存冲突 (409)，已阻止${actionLabel}；未确认编辑已保留，请先处理冲突。`,
        "error",
        4500
      );
      openConflictModal({ refresh: Boolean(_saveQueue.conflict.fetchError) });
      renderSaveStatusIndicator();
      return false;
    }
    for (let attempt = 0; attempt < 3; attempt += 1) {
      const res = await flushBlueprintSave();
      if (!res.ok) {
        showToast(
          res.status === "conflict"
            ? `保存冲突 (409)，已阻止${actionLabel}；未确认编辑已保留，请先处理冲突。`
            : `未确认编辑保存失败（${res.status}），已阻止${actionLabel}；编辑内容仍保留。`,
          "error",
          4500
        );
        if (res.status === "conflict") {
          openConflictModal({ refresh: Boolean(_saveQueue.conflict?.fetchError) });
        }
        renderSaveStatusIndicator();
        return false;
      }
      if (!_saveQueue.patch && !_saveQueue.inFlight) {
        return true;
      }
    }
    return !_saveQueue.patch;
  }

  function scheduleBlueprintSave(patchPayload:WireRecord) {
    if (!state.currentProject || state.currentProject.isSandbox) return;
    const pid = state.currentProject.project_id;
    const activeVariant = state.currentProject.active_variant || "A";

    if (scope._resolveInFlight && _saveQueue.projectId === pid && _saveQueue.activeVariant === activeVariant) {
      _saveQueue.postResolvePatch = _mergePatchPayload(_saveQueue.postResolvePatch, patchPayload);
      _saveQueue.dirty = true;
      renderSaveStatusIndicator();
      return;
    }

    if (_saveQueue.patch && (_saveQueue.projectId !== pid || _saveQueue.activeVariant !== activeVariant)) {
      flushBlueprintSave();
    }

    if (!_saveQueue.patch && !_saveQueue.inFlightPatch) {
      _saveQueue.projectId = pid;
      _saveQueue.activeVariant = activeVariant;
      _saveQueue.baseRevision = Number.isInteger(state.currentProject.revision)
        ? state.currentProject.revision
        : null;
      const confirmedMatches =
        scope._confirmedSnapshot &&
        scope._confirmedSnapshot.project_id === pid &&
        (!Number.isInteger(_saveQueue.baseRevision) || scope._confirmedSnapshot.revision === _saveQueue.baseRevision) &&
        (!scope._confirmedSnapshot.active_variant || scope._confirmedSnapshot.active_variant === activeVariant);
      _saveQueue.baseSnapshot = _cloneJson(confirmedMatches ? scope._confirmedSnapshot : state.currentProject);
    }
    _saveQueue.patch = _mergePatchPayload(_saveQueue.patch, patchPayload);
    _saveQueue.dirty = true;

    // If a 409 conflict is already active with server data, update the diff model in place rather than spamming stale 409 PUTs
    if (_saveQueue.conflict && _saveQueue.conflict.serverResponse) {
      _saveQueue.lastStatus = "conflict";
      _saveQueue.conflict = _buildConflictModel({
        pid: _saveQueue.projectId,
        expectedVariant: _saveQueue.activeVariant,
        baseRev: _saveQueue.baseRevision,
        baseSnapshot: _saveQueue.baseSnapshot,
        pendingPatch: _cloneJson(_saveQueue.patch),
        serverResponse: _saveQueue.conflict.serverResponse,
        errorDetail: _saveQueue.conflict.detail,
        fetchError: null,
        previousConflict: _saveQueue.conflict,
      });
      renderSaveStatusIndicator();
      renderConflictModal();
      return;
    }

    if (_saveQueue.lastStatus === "idle") {
      _saveQueue.lastStatus = "dirty";
    }
    renderSaveStatusIndicator();

    if (_saveQueue.timer) global.clearTimeout(_saveQueue.timer);
    _saveQueue.timer = global.setTimeout(() => {
      _saveQueue.timer = null;
      flushBlueprintSave();
    }, state.currentProject?.render_manifests?.audio?.dry_digest &&
      (patchPayload?.tracks_mix || patchPayload?.master_preset) ? 45 : 260);
  }

  function applyProjectResponse(res:WireRecord, resetSection = false) {
    if (!res || !res.project) return;
    state.currentProject = { ...res.project, isSandbox: false };
    state.liveG4 = res.g4 ?? null;
    state.undoDepth = Number(res.project.undo_depth ?? res.undo_depth ?? 0);
    scope._confirmedSnapshot = _cloneJson(state.currentProject);
    if (res.artifact_urls) {
      state.artifactUrls = res.artifact_urls;
    }
    if (res.lyric_lint) {
      state.lyricLint = res.lyric_lint;
    } else if (res.project.blueprint?.provenance?.lyric_linter) {
      state.lyricLint = res.project.blueprint.provenance.lyric_linter;
    }

    const bp = state.currentProject.blueprint;
    if (bp && Array.isArray(bp.sections) && bp.sections.length) {
      const exists = bp.sections.some((s) => s.id === state.activeSectionId);
      if (resetSection || !exists) {
        const preferred = bp.sections.find((s) => s.kind === "Verse") || bp.sections[0];
        state.activeSectionId = preferred.id;
      }
      state.wishForm.mood_x = Number(bp.mood_x ?? 0.62);
      state.wishForm.mood_y = Number(bp.mood_y ?? 0.58);
      synth.setBlueprint(bp);
    }

    const compare=byId("compare-audio");
    const reference=state.artifactUrls?.master_compare_wav || state.artifactUrls?.master_whitebox_wav;
    const ab=byId("btn-ab-compare");
    if (ab) ab.disabled=!reference;
    if(compare?.dataset && compare.dataset.reference!==(reference||"")){
      compare?.pause?.();
      compare.dataset.reference=reference||"";
      if(reference) compare.src=reference;
      else compare?.removeAttribute?.("src");
      compareMix(false);
    }
    // Update rendered audio source if master_wav is available (cache-bust on every render/update)
    const audioEl = byId("rendered-audio");
    if (audioEl && state.artifactUrls.master_wav) {
      const renderStamp = res.render_result ? String(Date.now()) : (res.project.updated_at || "1");
      const versionKey = `${state.artifactUrls.master_wav}|${renderStamp}`;
      if (audioEl.dataset.versionKey !== versionKey) {
        const resume = res.render_result?.remixed && state.transport.playSource==="wav" &&
          state.transport.playing && !audioEl.paused;
        const cursor = audioEl.currentTime;
        audioEl.dataset.versionKey = versionKey;
        audioEl.src = `${state.artifactUrls.master_wav}?v=${encodeURIComponent(renderStamp)}`;
        if(resume) startPlayback(null,cursor);
      }
    }

    renderAll();
    renderSaveStatusIndicator();
    reportUiFocus();
    emitChange("project");
  }

  // ====================================================================
  return {discardPendingEdits, flushBlueprintSave, ensureSavedBeforeAction, scheduleBlueprintSave, applyProjectResponse};
}
