// Migrated from 273b6ec frontend/studio.js:1868–2486.
import type {StudioRuntime} from './runtime.js';
import type {Choice,ConflictSummary,PendingSaveState,SaveOutcome,WireRecord} from './types.js';
import {_cloneJson,_isHttp409Error,_mergePatchPayload,_summarizeConflictForApi} from './save-context.js';
import {_buildConflictModel,_buildResolvedSubmission,_recomputeConflictFlags} from './conflict-model.js';
export function installConflict(scope:StudioRuntime):Pick<StudioRuntime,'renderSaveStatusIndicator'|'renderConflictModal'|'setConflictChoice'|'setAllConflictChoices'|'inspectSaveConflict'|'openConflictModal'|'closeConflictModal'|'resolveSaveConflict'|'discardConflictAndReload'|'getPendingSaveState'> {
  const {global, state, _saveQueue} = scope;
  const emitChange:StudioRuntime['emitChange']=(...args)=>scope.emitChange(...args);
  const setBusy:StudioRuntime['setBusy']=(...args)=>scope.setBusy(...args);
  const showToast:StudioRuntime['showToast']=(...args)=>scope.showToast(...args);
  const apiRequest:StudioRuntime['apiRequest']=(path,options)=>scope.apiRequest(path,options);
  const discardPendingEdits:StudioRuntime['discardPendingEdits']=(...args)=>scope.discardPendingEdits(...args);
  const flushBlueprintSave:StudioRuntime['flushBlueprintSave']=(...args)=>scope.flushBlueprintSave(...args);
  const applyProjectResponse:StudioRuntime['applyProjectResponse']=(...args)=>scope.applyProjectResponse(...args);
  const refreshProjectsList:StudioRuntime['refreshProjectsList']=(...args)=>scope.refreshProjectsList(...args);
  const selectProject:StudioRuntime['selectProject']=(...args)=>scope.selectProject(...args);
  const updateHistoryControls:StudioRuntime['updateHistoryControls']=(...args)=>scope.updateHistoryControls(...args);
  const openModal:StudioRuntime['openModal']=(...args)=>scope.openModal(...args);
  const closeModal:StudioRuntime['closeModal']=(...args)=>scope.closeModal(...args);
  const byId = ((id:string)=>scope.byId(id)) as StudioRuntime['byId'];
  function renderSaveStatusIndicator() {
    updateHistoryControls();
    const btn = byId("btn-save-status");
    const led = byId("save-status-led");
    const txt = byId("save-status-text");
    if (!btn) return;

    const hasConflict = Boolean(_saveQueue.conflict || _saveQueue.lastStatus === "conflict");
    const hasFailed = Boolean(!hasConflict && _saveQueue.lastStatus === "failed" && _saveQueue.dirty);
    const hasDirty = Boolean(_saveQueue.dirty || _saveQueue.patch || _saveQueue.inFlightPatch);

    if (!hasConflict && !hasFailed) {
      btn.hidden = true;
      btn.classList.remove("is-conflict", "is-failed");
      btn.dataset.saveState = hasDirty ? "dirty" : "clean";
      return;
    }

    btn.hidden = false;
    btn.classList.toggle("is-conflict", hasConflict);
    btn.classList.toggle("is-failed", hasFailed);
    btn.dataset.saveState = hasConflict ? "conflict" : "failed";

    if (led) {
      led.className = `status-led ${hasConflict ? "danger" : "warn"}`;
    }
    if (txt) {
      if (hasConflict) {
        const c = _saveQueue.conflict;
        const revSpan =
          c && Number.isInteger(c.baseRevision) && Number.isInteger(c.serverRevision)
            ? ` (r${c.baseRevision}→r${c.serverRevision})`
            : "";
        txt.textContent = `保存冲突${revSpan} · 处理`;
      } else {
        txt.textContent = "保存失败 · 点击重试";
      }
    }
    btn.title = hasConflict
      ? "存在未处理的 409 保存冲突，点击打开冲突对比窗口"
      : `上次保存失败：${_saveQueue.lastError?.message || "请重试"}`;
  }

  function renderConflictModal() {
    const conflict = _saveQueue.conflict;
    const banner = byId("conflict-summary-banner");
    const metaStrip = byId("conflict-meta-strip");
    const quickBar = byId("conflict-quick-actions");
    const list = byId("conflict-fields-list");
    const errBox = byId("conflict-error-box");
    const applyBtn = byId("btn-conflict-apply");
    if (!list) return;

    list.innerHTML = "";
    if (metaStrip) metaStrip.innerHTML = "";
    if (errBox) {
      errBox.hidden = true;
      errBox.textContent = "";
    }

    if (!conflict) {
      if (banner) {
        banner.className = "conflict-banner";
        banner.textContent = "当前没有未处理的保存冲突。";
      }
      if (quickBar) quickBar.hidden = true;
      if (applyBtn) applyBtn.disabled = true;
      return;
    }

    _recomputeConflictFlags(conflict);

    if (metaStrip) {
      const pills = [
        ["工程", conflict.projectId || "—"],
        ["本地基线修订", Number.isInteger(conflict.baseRevision) ? `rev ${conflict.baseRevision}` : "—"],
        ["服务端最新修订", Number.isInteger(conflict.serverRevision) ? `rev ${conflict.serverRevision}` : "读取失败"],
        ["变体", conflict.variantMismatch ? `${conflict.expectedVariant} → ${conflict.serverVariant}` : (conflict.serverVariant || conflict.expectedVariant || "A")],
      ];
      for (const [k, v] of pills) {
        const pill = document.createElement("span");
        pill.className = "conflict-meta-pill";
        pill.textContent = `${k}: `;
        const strong = document.createElement("strong");
        strong.textContent = String(v);
        pill.appendChild(strong);
        metaStrip.appendChild(pill);
      }
    }

    if (conflict.fetchError) {
      if (banner) {
        banner.className = "conflict-banner is-error";
        banner.textContent = `无法读取服务端最新蓝图（${conflict.fetchError}）。您的本地未确认补丁仍安全保留，请点击「刷新服务端最新版」重试。`;
      }
      if (quickBar) quickBar.hidden = false;
      if (applyBtn) {
        applyBtn.disabled = true;
        applyBtn.textContent = "等待读取服务端最新版";
      }
      return;
    }

    const conflictEntries = conflict.entries.filter((e) => e.status === "conflict");
    const safeReplayEntries = conflict.entries.filter((e) => e.status === "safe_replay");
    const chosenConflicts = conflictEntries.filter((e) => e.choice === "local" || e.choice === "server").length;

    if (banner) {
      if (conflict.hasSameFieldConflicts) {
        banner.className = "conflict-banner has-conflict";
        banner.textContent = `检测到 ${conflictEntries.length} 项同字段并发冲突${
          safeReplayEntries.length ? `，以及 ${safeReplayEntries.length} 项无重叠本地修改` : ""
        }。请为每个冲突字段选择保留「本地版本」或「服务端版本」，再提交新修订。`;
      } else if (conflict.hasNonOverlappingReplays) {
        banner.className = "conflict-banner";
        banner.textContent = `好消息：服务端已更新至 rev ${conflict.serverRevision}，但您的 ${safeReplayEntries.length} 项本地修改与服务端变更无字段重叠，可直接安全重放并保留双端修改。`;
      } else {
        banner.className = "conflict-banner";
        banner.textContent = `服务端最新修订 rev ${conflict.serverRevision} 已包含您的修改（无剩余差异），点击确认即可同步最新版并清除脏态。`;
      }
    }

    if (quickBar) {
      quickBar.hidden = false;
      const btnLocal = byId("btn-conflict-choose-local");
      const btnServer = byId("btn-conflict-choose-server");
      if (btnLocal) btnLocal.hidden = !conflict.hasSameFieldConflicts;
      if (btnServer) btnServer.hidden = !conflict.hasSameFieldConflicts;
    }

    const badgeTextMap = {
      conflict: "同字段冲突 · 需选择",
      safe_replay: "无重叠 · 可安全重放",
      remote_only: "服务端新变更 · 自动保留",
      converged: "双端已一致",
    };

    for (const entry of conflict.entries) {
      const card = document.createElement("div");
      card.className = `conflict-entry-card status-${entry.status}`;
      card.dataset.entryId = entry.id;
      card.dataset.entryStatus = entry.status;
      card.dataset.entryChoice = entry.choice || "";

      const head = document.createElement("div");
      head.className = "conflict-entry-head";
      const titleEl = document.createElement("span");
      titleEl.className = "conflict-entry-title";
      titleEl.textContent = entry.label;
      const badgeEl = document.createElement("span");
      badgeEl.className = `conflict-status-badge status-${entry.status}`;
      badgeEl.textContent = badgeTextMap[entry.status] || entry.status;
      head.appendChild(titleEl);
      head.appendChild(badgeEl);
      card.appendChild(head);

      const grid = document.createElement("div");
      grid.className = "conflict-values-grid";
      const cols = [
        ["原基线值", entry.baseDisplay],
        ["我的本地修改", entry.localDisplay],
        ["服务端最新值", entry.serverDisplay],
      ];
      for (const [colLabel, colVal] of cols) {
        const box = document.createElement("div");
        box.className = "conflict-val-box";
        const lbl = document.createElement("span");
        lbl.className = "conflict-val-label";
        lbl.textContent = colLabel;
        const valEl = document.createElement("span");
        valEl.className = "conflict-val-text";
        valEl.textContent = colVal;
        box.appendChild(lbl);
        box.appendChild(valEl);
        grid.appendChild(box);
      }
      card.appendChild(grid);

      if (entry.reason) {
        const note = document.createElement("div");
        note.className = "conflict-entry-note";
        note.textContent = entry.reason;
        card.appendChild(note);
      }

      if (entry.status === "conflict" || entry.status === "safe_replay") {
        const choicesRow = document.createElement("div");
        choicesRow.className = "conflict-choice-group";

        const localBtn = document.createElement("button");
        localBtn.type = "button";
        localBtn.className = `conflict-choice-btn ${entry.choice === "local" ? "selected-local" : ""}`;
        localBtn.dataset.entryId = entry.id;
        localBtn.dataset.conflictChoice = "local";
        localBtn.setAttribute("aria-pressed", entry.choice === "local" ? "true" : "false");
        localBtn.textContent = `保留本地版本 (${entry.localDisplay})`;
        localBtn.addEventListener("click", () => setConflictChoice(entry.id, "local"));

        const serverBtn = document.createElement("button");
        serverBtn.type = "button";
        serverBtn.className = `conflict-choice-btn ${entry.choice === "server" ? "selected-server" : ""}`;
        serverBtn.dataset.entryId = entry.id;
        serverBtn.dataset.conflictChoice = "server";
        serverBtn.setAttribute("aria-pressed", entry.choice === "server" ? "true" : "false");
        serverBtn.textContent = `保留服务端版本 (${entry.serverDisplay})`;
        serverBtn.addEventListener("click", () => setConflictChoice(entry.id, "server"));

        choicesRow.appendChild(localBtn);
        choicesRow.appendChild(serverBtn);
        card.appendChild(choicesRow);
      }

      list.appendChild(card);
    }

    if (applyBtn) {
      applyBtn.disabled = !conflict.allResolved;
      if (!conflict.allResolved) {
        applyBtn.textContent = `请先选择冲突字段 (${chosenConflicts}/${conflictEntries.length})`;
      } else {
        const previewSub = _buildResolvedSubmission(conflict);
        if (previewSub.adoptServerOnly) {
          applyBtn.textContent = `采用服务端最新版 (rev ${conflict.serverRevision}) 并清除脏态`;
        } else if (conflict.canAutoSafeReplay) {
          applyBtn.textContent = `安全重放非重叠补丁并保存 (rev ${conflict.serverRevision} → ${conflict.serverRevision + 1})`;
        } else {
          applyBtn.textContent = `应用选择并提交新修订 (rev ${conflict.serverRevision} → ${conflict.serverRevision + 1})`;
        }
      }
    }
  }

  function setConflictChoice(entryId:string,choice:Choice) {
    if (!["local", "server"].includes(choice) || !_saveQueue.conflict) return false;
    const entry = (_saveQueue.conflict.entries || []).find((e) => e.id === entryId || e.field === entryId);
    if (!entry || (entry.status !== "conflict" && entry.status !== "safe_replay")) return false;
    entry.choice = choice;
    _recomputeConflictFlags(_saveQueue.conflict);
    renderConflictModal();
    emitChange("conflict");
    return true;
  }

  function setAllConflictChoices(choice:Choice) {
    if (!["local", "server"].includes(choice) || !_saveQueue.conflict) return false;
    for (const entry of _saveQueue.conflict.entries || []) {
      if (entry.status === "conflict") {
        entry.choice = choice;
      }
    }
    _recomputeConflictFlags(_saveQueue.conflict);
    renderConflictModal();
    emitChange("conflict");
    return true;
  }

  async function inspectSaveConflict(opts:WireRecord = {}):Promise<ConflictSummary|null> {
    if (!opts.fromFlush && _saveQueue.inFlight) {
      await _saveQueue.inFlight;
    }
    const pid = _saveQueue.projectId || (state.currentProject && !state.currentProject.isSandbox ? state.currentProject.project_id : null);
    if (!pid || !_saveQueue.patch) {
      return null;
    }
    const reqDiscardEpoch = scope._discardEpoch;
    const reqGen = scope._viewGen;
    const expectedVariant = _saveQueue.activeVariant || state.currentProject?.active_variant || "A";
    const baseRev = _saveQueue.baseRevision;
    const baseSnapshot = _saveQueue.baseSnapshot;
    const pendingPatch = _cloneJson(_saveQueue.patch);
    const prevConflict = opts.preserveChoices ? _saveQueue.conflict : null;
    const errorDetail = opts.errorDetail || _saveQueue.conflict?.detail || _saveQueue.lastError?.message || "";

    let serverResponse = null;
    let fetchError = null;
    try {
      serverResponse = await apiRequest(`/api/projects/${encodeURIComponent(pid)}`);
    } catch (err) {
      fetchError = err?.message || String(err);
    }

    if (reqDiscardEpoch !== scope._discardEpoch || reqGen !== scope._viewGen) {
      return null;
    }

    // Re-read latest accumulated patch in case user edited while GET was in flight
    const currentPatch = _cloneJson(_saveQueue.patch || pendingPatch);
    const model = _buildConflictModel({
      pid,
      expectedVariant,
      baseRev,
      baseSnapshot,
      pendingPatch: currentPatch,
      serverResponse,
      errorDetail,
      fetchError,
      previousConflict: prevConflict,
    });
    _saveQueue.conflict = model;
    _saveQueue.lastStatus = "conflict";
    renderSaveStatusIndicator();
    renderConflictModal();
    if (opts.openModal !== false && (!fetchError || !opts.silentOnFetchError)) {
      openModal("modal-save-conflict");
    }
    emitChange("conflict");
    return _summarizeConflictForApi(model);
  }

  async function openConflictModal(opts:WireRecord = {}) {
    if (!_saveQueue.conflict && _saveQueue.patch) {
      await inspectSaveConflict({ openModal: true, preserveChoices: true });
      return;
    }
    if (opts.refresh && _saveQueue.patch) {
      await inspectSaveConflict({ openModal: true, preserveChoices: true });
      return;
    }
    renderConflictModal();
    openModal("modal-save-conflict");
  }

  function closeConflictModal() {
    closeModal("modal-save-conflict");
  }

  async function resolveSaveConflict(options:WireRecord = {}):Promise<SaveOutcome> {
    if (scope._resolveInFlight) {
      return await scope._resolveInFlight;
    }
    const run = (async () => {
      if (_saveQueue.timer) {
        global.clearTimeout(_saveQueue.timer);
        _saveQueue.timer = null;
      }
      if (_saveQueue.inFlight) {
        await _saveQueue.inFlight;
      }
      if (!_saveQueue.patch && !_saveQueue.conflict) {
        closeModal("modal-save-conflict");
        return { ok: true, status: "noop" };
      }

      const reqDiscardEpoch = scope._discardEpoch;
      const reqGen = scope._viewGen;

      if (!_saveQueue.conflict || !_saveQueue.conflict.serverProject || options.refresh) {
        const refreshed = await inspectSaveConflict({
          openModal: false,
          preserveChoices: true,
        });
        if (!refreshed || reqDiscardEpoch !== scope._discardEpoch || reqGen !== scope._viewGen) {
          return { ok: false, status: "aborted" };
        }
      }

      const conflict = _saveQueue.conflict;
      if (!conflict || conflict.fetchError || !conflict.serverProject) {
        return {
          ok: false,
          status: "fetch_failed",
          error: conflict?.fetchError || "无法读取服务端最新蓝图",
        };
      }

      if (options.strategy === "keep_server") {
        for (const e of conflict.entries) {
          if (e.status === "conflict" || e.status === "safe_replay") e.choice = "server";
        }
      } else if (options.strategy === "keep_local") {
        for (const e of conflict.entries) {
          if (e.status === "conflict" || e.status === "safe_replay") e.choice = "local";
        }
      } else if (options.strategy === "merge_non_overlapping") {
        if (conflict.hasSameFieldConflicts) {
          renderConflictModal();
          return {
            ok: false,
            status: "needs_choice",
            unresolvedFields: conflict.entries.filter((e) => e.status === "conflict").map((e) => e.id),
          };
        }
      }

      if (options.choices && typeof options.choices === "object") {
        for (const [key, val] of Object.entries(options.choices)) {
          if (val === "local" || val === "server") {
            setConflictChoice(key, val);
          }
        }
      }

      _recomputeConflictFlags(conflict);
      const unresolved = conflict.entries.filter(
        (e) => e.status === "conflict" && e.choice !== "local" && e.choice !== "server"
      );
      if (unresolved.length > 0) {
        renderConflictModal();
        showToast(`请先为 ${unresolved.length} 项同字段冲突选择保留版本。`, "warn", 3200);
        return {
          ok: false,
          status: "needs_choice",
          unresolvedFields: unresolved.map((e) => e.id),
        };
      }

      const submission = _buildResolvedSubmission(conflict);
      const pid = conflict.projectId;
      const errBox = byId("conflict-error-box");
      if (errBox) {
        errBox.hidden = true;
        errBox.textContent = "";
      }

      // Case A: All chosen values already match server (e.g. user chose "keep server" for all conflicting fields)
      if (submission.adoptServerOnly) {
        if (reqDiscardEpoch !== scope._discardEpoch || reqGen !== scope._viewGen) {
          return { ok: false, status: "stale_aborted" };
        }
        const adoptedRes = conflict.serverResponse;
        _saveQueue.patch = null;
        _saveQueue.inFlightPatch = null;
        _saveQueue.projectId = null;
        _saveQueue.activeVariant = null;
        _saveQueue.baseRevision = null;
        _saveQueue.baseSnapshot = null;
        _saveQueue.lastError = null;
        _saveQueue.lastStatus = "idle";
        _saveQueue.conflict = null;
        _saveQueue.dirty = false;
        closeModal("modal-save-conflict");
        if (state.currentProject && !state.currentProject.isSandbox && state.currentProject.project_id === pid) {
          applyProjectResponse(adoptedRes, false);
          const bpmEl = byId("global-bpm");
          if (bpmEl && state.currentProject?.blueprint) {
            (bpmEl as unknown as {value:number}).value = state.currentProject.blueprint.bpm;
          }
          refreshProjectsList();
        }
        renderSaveStatusIndicator();
        showToast(`已采用服务端最新版本 (rev ${conflict.serverRevision})，未确认草稿已清除。`, "success", 3200);
        return {
          ok: true,
          status: "adopted_server",
          revision: conflict.serverRevision,
          response: adoptedRes,
        };
      }

      // Case B: Submit merged patch against serverRevision (preserving original baseSnapshot in case of recursive 409)
      _saveQueue.postResolvePatch = null;
      const reqSeq = ++scope._saveSeq;
      let currentTargetRev = conflict.serverRevision;
      let res = null;

      setBusy(true);
      try {
        if (submission.unlockFirst) {
          const unlockRes = await apiRequest(`/api/projects/${encodeURIComponent(pid)}/blueprint`, {
            method: "PUT",
            body: { ...submission.unlockFirst, expected_revision: currentTargetRev },
          });
          currentTargetRev = unlockRes?.project?.revision ?? currentTargetRev + 1;
          res = unlockRes;
        }
        if (Object.keys(submission.patch).length > 0) {
          res = await apiRequest(`/api/projects/${encodeURIComponent(pid)}/blueprint`, {
            method: "PUT",
            body: { ...submission.patch, expected_revision: currentTargetRev },
          });
        }
      } catch (err) {
        if (reqDiscardEpoch !== scope._discardEpoch || reqGen !== scope._viewGen) {
          return { ok: false, status: "stale_aborted", error: err };
        }
        if (_saveQueue.postResolvePatch) {
          _saveQueue.patch = _mergePatchPayload(_saveQueue.patch, _saveQueue.postResolvePatch);
          _saveQueue.postResolvePatch = null;
        }
        const isConflictAgain = _isHttp409Error(err);
        _saveQueue.lastError = err;
        _saveQueue.dirty = true;
        if (isConflictAgain) {
          _saveQueue.lastStatus = "conflict";
          const refreshed = await inspectSaveConflict({
            errorDetail: String(err?.message || ""),
            openModal: true,
            preserveChoices: true,
          });
          if (errBox) {
            errBox.hidden = false;
            errBox.textContent = `提交期间服务端再次发生更新 (${err.message})，已刷新最新冲突对比，请重新确认。`;
          }
          showToast("服务端在提交期间再次更新 (409)，已刷新最新差异。", "warn", 4000);
          return {
            ok: false,
            status: "conflict",
            error: err,
            conflict: refreshed,
          };
        }
        if (errBox) {
          errBox.hidden = false;
          errBox.textContent = `合并提交失败：${err.message}（本地补丁仍已保留，可稍后重试）`;
        }
        showToast(`合并提交失败（${err.message}），本地补丁已保留。`, "error", 4500);
        renderSaveStatusIndicator();
        return { ok: false, status: "failed", error: err };
      } finally {
        setBusy(false);
      }

      if (reqDiscardEpoch !== scope._discardEpoch) {
        return { ok: true, status: "stale_ignored", response: res };
      }

      const stillSameProject =
        state.currentProject &&
        !state.currentProject.isSandbox &&
        state.currentProject.project_id === pid;
      const stillSameView = reqGen === scope._viewGen;

      // Did user make brand-new edits while resolution PUT was in flight?
      const postEdits = _saveQueue.postResolvePatch;
      _saveQueue.postResolvePatch = null;
      if (postEdits && Object.keys(postEdits).length > 0 && res?.project) {
        scope._confirmedSnapshot = _cloneJson(res.project);
        _saveQueue.patch = postEdits;
        _saveQueue.baseRevision = res.project.revision;
        _saveQueue.baseSnapshot = _cloneJson(res.project);
        _saveQueue.conflict = null;
        _saveQueue.lastError = null;
        _saveQueue.lastStatus = "dirty";
        _saveQueue.dirty = true;
        if (stillSameProject && stillSameView) {
          state.currentProject.revision = res.project.revision;
        }
        closeModal("modal-save-conflict");
        renderSaveStatusIndicator();
        if (_saveQueue.timer) global.clearTimeout(_saveQueue.timer);
        _saveQueue.timer = global.setTimeout(() => {
          _saveQueue.timer = null;
          flushBlueprintSave();
        }, 260);
        return { ok: true, status: "resolved", revision: res.project.revision, response: res, hasMorePending: true };
      }

      _saveQueue.projectId = null;
      _saveQueue.activeVariant = null;
      _saveQueue.baseRevision = null;
      _saveQueue.baseSnapshot = null;
      _saveQueue.patch = null;
      _saveQueue.inFlightPatch = null;
      _saveQueue.postResolvePatch = null;
      _saveQueue.lastError = null;
      _saveQueue.lastStatus = "idle";
      _saveQueue.conflict = null;
      _saveQueue.dirty = false;

      closeModal("modal-save-conflict");
      if (stillSameProject && stillSameView && reqSeq === scope._saveSeq) {
        applyProjectResponse(res, false);
        const bpmEl = byId("global-bpm");
        if (bpmEl && state.currentProject?.blueprint) {
          (bpmEl as unknown as {value:number}).value = state.currentProject.blueprint.bpm;
        }
        refreshProjectsList();
      }
      renderSaveStatusIndicator();
      showToast(
        `冲突已处理并保存至 rev ${res?.project?.revision ?? ""}（BPM ${res?.project?.blueprint?.bpm ?? ""} · ${res?.project?.blueprint?.key_root ?? ""}）`,
        "success",
        3800
      );
      return {
        ok: true,
        status: "resolved",
        revision: res?.project?.revision ?? null,
        response: res,
      };
    })();

    scope._resolveInFlight = run;
    try {
      return await run;
    } finally {
      if (scope._resolveInFlight === run) {
        scope._resolveInFlight = null;
      }
    }
  }

  async function discardConflictAndReload() {
    if (_saveQueue.conflict && _saveQueue.conflict.serverResponse) {
      return await resolveSaveConflict({ strategy: "keep_server" });
    }
    const pid = _saveQueue.projectId || (state.currentProject && !state.currentProject.isSandbox ? state.currentProject.project_id : null);
    discardPendingEdits();
    if (pid) {
      await selectProject(pid, { forceDiscard: true });
    }
    return { ok: true, status: "adopted_server" };
  }

  function getPendingSaveState():PendingSaveState {
    return {
      projectId: _saveQueue.projectId,
      activeVariant: _saveQueue.activeVariant,
      baseRevision: _saveQueue.baseRevision,
      dirty: Boolean(_saveQueue.dirty || _saveQueue.patch || _saveQueue.inFlightPatch),
      patch: _cloneJson(_saveQueue.patch || _saveQueue.inFlightPatch),
      hasInFlight: Boolean(_saveQueue.inFlight),
      lastError: _saveQueue.lastError ? String(_saveQueue.lastError.message || _saveQueue.lastError) : null,
      status: _saveQueue.lastStatus,
      hasConflict: Boolean(_saveQueue.conflict || _saveQueue.lastStatus === "conflict"),
      conflict: _summarizeConflictForApi(_saveQueue.conflict),
    };
  }
  return {renderSaveStatusIndicator, renderConflictModal, setConflictChoice, setAllConflictChoices, inspectSaveConflict, openConflictModal, closeConflictModal, resolveSaveConflict, discardConflictAndReload, getPendingSaveState};
}
