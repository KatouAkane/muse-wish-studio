// Migrated from 273b6ec frontend/studio.js:1296–1867.
import type {Choice,ConflictEntry,ConflictInput,ConflictModel,Project,WireRecord} from './types.js';
import {CONFLICT_SCALAR_FIELDS,CONFLICT_FIELD_LABELS,_cloneJson,_deepEqual,_normalizeScalar,
  _sectionContentWithoutLock,_formatFieldValue,_readProjectScalar,_getBlueprintForVariant} from './save-context.js';
export function _buildConflictModel({
    pid,
    expectedVariant,
    baseRev,
    baseSnapshot,
    pendingPatch,
    serverResponse,
    errorDetail,
    fetchError,
    previousConflict,
  }:ConflictInput):ConflictModel {
    const remoteProject:Project|null = serverResponse?.project || null;
    const prevChoiceById = new Map<string,Choice>();
    const prevServerValById = new Map<string,unknown>();
    if (previousConflict && Array.isArray(previousConflict.entries)) {
      for (const pe of previousConflict.entries) {
        if (pe.choice) prevChoiceById.set(pe.id, pe.choice);
        prevServerValById.set(pe.id, pe.serverValue);
      }
    }

    if (fetchError || !remoteProject) {
      return {
        projectId: pid,
        expectedVariant,
        baseRevision: baseRev,
        serverRevision: null,
        serverVariant: null,
        serverResponse: null,
        serverProject: null,
        detail: errorDetail || "",
        fetchError: fetchError || "未能获取服务端最新工程状态。",
        variantMismatch: false,
        isLockedSectionConflict: false,
        entries: [],
        hasSameFieldConflicts: false,
        hasNonOverlappingReplays: false,
        canAutoSafeReplay: false,
        allResolved: false,
      };
    }

    const variantMismatch = Boolean(
      expectedVariant && remoteProject.active_variant && remoteProject.active_variant !== expectedVariant
    );
    const baseBp = _getBlueprintForVariant(baseSnapshot, expectedVariant);
    const remoteBp = _getBlueprintForVariant(remoteProject, expectedVariant);
    const hasReliableBase = Boolean(
      baseSnapshot &&
        baseBp &&
        baseSnapshot.project_id === pid &&
        (!Number.isInteger(baseRev) || !Number.isInteger(baseSnapshot.revision) || baseSnapshot.revision === baseRev)
    );
    const isLockedSectionConflict = Boolean(
      Number.isInteger(baseRev) &&
        Number.isInteger(remoteProject.revision) &&
        remoteProject.revision === baseRev &&
        /locked|unlock/i.test(String(errorDetail || ""))
    );

    const patch = pendingPatch || {};
    const entries:ConflictEntry[] = [];

    function _restoreChoice(id, status, serverVal) {
      const prev = prevChoiceById.get(id);
      if (status === "safe_replay") {
        return prev === "server" ? "server" : "local";
      }
      if (status === "conflict") {
        if (prev && prevServerValById.has(id) && _deepEqual(prevServerValById.get(id), serverVal)) {
          return prev;
        }
        return null;
      }
      return "server";
    }

    function _classifyThreeWay(localVal, baseVal, serverVal, forceConflict = false) {
      if (!forceConflict && _deepEqual(localVal, serverVal)) {
        return "converged";
      }
      if (!forceConflict && hasReliableBase && !variantMismatch && _deepEqual(serverVal, baseVal) && !_deepEqual(localVal, baseVal)) {
        return "safe_replay";
      }
      return "conflict";
    }

    // 1. Active variant mismatch
    if (variantMismatch) {
      const id = "active_variant";
      entries.push({
        id,
        field: "active_variant",
        subKey: null,
        label: CONFLICT_FIELD_LABELS.active_variant,
        status: "conflict",
        baseValue: expectedVariant,
        localValue: expectedVariant,
        serverValue: remoteProject.active_variant,
        baseDisplay: `Variant ${expectedVariant}`,
        localDisplay: `保持 Variant ${expectedVariant} 并重放本地修改`,
        serverDisplay: `Variant ${remoteProject.active_variant}`,
        choice: _restoreChoice(id, "conflict", remoteProject.active_variant),
        remotelyLocked: false,
        reason: `另一客户端已将活动变体切换为 ${remoteProject.active_variant}，请先决定保留哪一变体。`,
      });
    }

    // 2. Scalar fields (local pending vs remote)
    for (const field of CONFLICT_SCALAR_FIELDS) {
      const hasLocal = Object.prototype.hasOwnProperty.call(patch, field) && patch[field] !== undefined;
      const baseVal = hasReliableBase ? _readProjectScalar(baseSnapshot, baseBp, field) : undefined;
      const serverVal = _readProjectScalar(remoteProject, remoteBp, field);

      if (hasLocal) {
        const localVal = _normalizeScalar(field, patch[field]);
        const status = _classifyThreeWay(localVal, baseVal, serverVal);
        entries.push({
          id: field,
          field,
          subKey: null,
          label: CONFLICT_FIELD_LABELS[field] || field,
          status,
          baseValue: baseVal,
          localValue: localVal,
          serverValue: serverVal,
          baseDisplay: _formatFieldValue(field, baseVal),
          localDisplay: _formatFieldValue(field, localVal),
          serverDisplay: _formatFieldValue(field, serverVal),
          choice: _restoreChoice(field, status, serverVal),
          remotelyLocked: false,
          reason:
            status === "safe_replay"
              ? "服务端未修改该字段，可安全重放到最新修订。"
              : status === "converged"
                ? "服务端最新值已与本地修改一致。"
                : "两端均修改了该字段（或缺少基线），请选择保留哪一版。",
        });
      } else if (hasReliableBase && !_deepEqual(serverVal, baseVal)) {
        entries.push({
          id: `remote:${field}`,
          field,
          subKey: null,
          label: CONFLICT_FIELD_LABELS[field] || field,
          status: "remote_only",
          baseValue: baseVal,
          localValue: baseVal,
          serverValue: serverVal,
          baseDisplay: _formatFieldValue(field, baseVal),
          localDisplay: "（本地未修改）",
          serverDisplay: _formatFieldValue(field, serverVal),
          choice: "server",
          remotelyLocked: false,
          reason: "另一客户端已保存该字段更新，合并提交时将自动保留服务端最新版。",
        });
      }
    }

    // 3. Section locks (per section_id)
    const baseSecMap = new Map((baseBp?.sections || []).map((s) => [s.id, s]));
    const remoteSecMap = new Map((remoteBp?.sections || []).map((s) => [s.id, s]));
    const localLocks = patch.section_locks && typeof patch.section_locks === "object" ? patch.section_locks : {};

    for (const [sid, rawLocked] of Object.entries(localLocks)) {
      const id = `section_locks:${sid}`;
      const baseSec = baseSecMap.get(sid);
      const remoteSec = remoteSecMap.get(sid);
      const baseVal = baseSec !== undefined ? Boolean(baseSec.locked) : undefined;
      const localVal = Boolean(rawLocked);
      const serverVal = remoteSec !== undefined ? Boolean(remoteSec.locked) : undefined;
      const status = _classifyThreeWay(localVal, baseVal, serverVal);
      const secLabel = remoteSec?.label || baseSec?.label || sid;
      entries.push({
        id,
        field: "section_locks",
        subKey: sid,
        label: `段落锁定 · ${secLabel}`,
        status,
        baseValue: baseVal,
        localValue: localVal,
        serverValue: serverVal,
        baseDisplay: _formatFieldValue("section_locks", baseVal),
        localDisplay: _formatFieldValue("section_locks", localVal),
        serverDisplay: _formatFieldValue("section_locks", serverVal),
        choice: _restoreChoice(id, status, serverVal),
        remotelyLocked: Boolean(serverVal),
        reason:
          status === "safe_replay"
            ? "服务端未改变该段锁状态，可安全重放。"
            : status === "converged"
              ? "服务端锁状态已与本地一致。"
              : "服务端与本地对该段锁定状态不一致，请选择保留哪一版。",
      });
    }
    if (hasReliableBase) {
      for (const [sid, remoteSec] of remoteSecMap.entries()) {
        if (Object.prototype.hasOwnProperty.call(localLocks, sid)) continue;
        const baseSec = baseSecMap.get(sid);
        if (baseSec && Boolean(baseSec.locked) !== Boolean(remoteSec.locked)) {
          entries.push({
            id: `remote:section_locks:${sid}`,
            field: "section_locks",
            subKey: sid,
            label: `段落锁定 · ${remoteSec.label || sid}`,
            status: "remote_only",
            baseValue: Boolean(baseSec.locked),
            localValue: Boolean(baseSec.locked),
            serverValue: Boolean(remoteSec.locked),
            baseDisplay: _formatFieldValue("section_locks", Boolean(baseSec.locked)),
            localDisplay: "（本地未修改）",
            serverDisplay: _formatFieldValue("section_locks", Boolean(remoteSec.locked)),
            choice: "server",
            remotelyLocked: Boolean(remoteSec.locked),
            reason: "另一客户端更新了该段锁状态，合并时将保留服务端最新版。",
          });
        }
      }
    }

    // 4. Tracks mix (per track name when base available)
    if (Array.isArray(patch.tracks_mix)) {
      const baseTracks = Array.isArray(baseBp?.tracks_mix) ? baseBp.tracks_mix : null;
      const remoteTracks = Array.isArray(remoteBp?.tracks_mix) ? remoteBp.tracks_mix : null;
      if (hasReliableBase && baseTracks && remoteTracks) {
        const baseByName = new Map(baseTracks.map((tr) => [tr.name, tr]));
        const remoteByName = new Map(remoteTracks.map((tr) => [tr.name, tr]));
        const handledTracks = new Set();
        for (const localTr of patch.tracks_mix) {
          const name = localTr?.name;
          if (!name) continue;
          const baseTr = baseByName.get(name);
          const remoteTr = remoteByName.get(name);
          if (baseTr && _deepEqual(localTr, baseTr)) {
            continue; // untouched locally
          }
          handledTracks.add(name);
          const id = `tracks_mix:${name}`;
          const status = _classifyThreeWay(localTr, baseTr, remoteTr);
          entries.push({
            id,
            field: "tracks_mix",
            subKey: name,
            label: `混音轨 · ${name}`,
            status,
            baseValue: _cloneJson(baseTr),
            localValue: _cloneJson(localTr),
            serverValue: _cloneJson(remoteTr),
            baseDisplay: _formatFieldValue("tracks_mix", baseTr),
            localDisplay: _formatFieldValue("tracks_mix", localTr),
            serverDisplay: _formatFieldValue("tracks_mix", remoteTr),
            choice: _restoreChoice(id, status, remoteTr),
            remotelyLocked: false,
            reason:
              status === "safe_replay"
                ? "服务端未改动该音轨混音参数，可安全重放。"
                : status === "converged"
                  ? "服务端该音轨参数已与本地一致。"
                  : "两端均调整了该音轨混音参数，请选择保留哪一版。",
          });
        }
        for (const remoteTr of remoteTracks) {
          const name = remoteTr?.name;
          if (!name || handledTracks.has(name)) continue;
          const baseTr = baseByName.get(name);
          if (baseTr && !_deepEqual(remoteTr, baseTr)) {
            entries.push({
              id: `remote:tracks_mix:${name}`,
              field: "tracks_mix",
              subKey: name,
              label: `混音轨 · ${name}`,
              status: "remote_only",
              baseValue: _cloneJson(baseTr),
              localValue: _cloneJson(baseTr),
              serverValue: _cloneJson(remoteTr),
              baseDisplay: _formatFieldValue("tracks_mix", baseTr),
              localDisplay: "（本地未修改）",
              serverDisplay: _formatFieldValue("tracks_mix", remoteTr),
              choice: "server",
              remotelyLocked: false,
              reason: "另一客户端调整了该音轨参数，合并时将保留服务端最新版。",
            });
          }
        }
      } else {
        const status = _classifyThreeWay(patch.tracks_mix, baseTracks, remoteTracks);
        entries.push({
          id: "tracks_mix",
          field: "tracks_mix",
          subKey: null,
          label: CONFLICT_FIELD_LABELS.tracks_mix,
          status,
          baseValue: _cloneJson(baseTracks),
          localValue: _cloneJson(patch.tracks_mix),
          serverValue: _cloneJson(remoteTracks),
          baseDisplay: _formatFieldValue("tracks_mix", baseTracks),
          localDisplay: _formatFieldValue("tracks_mix", patch.tracks_mix),
          serverDisplay: _formatFieldValue("tracks_mix", remoteTracks),
          choice: _restoreChoice("tracks_mix", status, remoteTracks),
          remotelyLocked: false,
          reason: "混音台参数存在并发变更，请选择保留哪一版。",
        });
      }
    }

    // 5. Sections content (per section id when base available)
    if (Array.isArray(patch.sections)) {
      const baseSecs = Array.isArray(baseBp?.sections) ? baseBp.sections : null;
      const remoteSecs = Array.isArray(remoteBp?.sections) ? remoteBp.sections : null;
      const sameStructure = Boolean(
        hasReliableBase &&
          baseSecs &&
          remoteSecs &&
          baseSecs.length === patch.sections.length &&
          baseSecs.length === remoteSecs.length &&
          patch.sections.every((s, idx) => s?.id && s.id === baseSecs[idx]?.id && s.id === remoteSecs[idx]?.id)
      );
      if (sameStructure) {
        const handledSecs = new Set();
        for (const localSec of patch.sections) {
          const sid = localSec.id;
          const baseSec = baseSecMap.get(sid);
          const remoteSec = remoteSecMap.get(sid);
          const localContent = _sectionContentWithoutLock(localSec);
          const baseContent = _sectionContentWithoutLock(baseSec);
          const remoteContent = _sectionContentWithoutLock(remoteSec);
          if (_deepEqual(localContent, baseContent)) {
            continue; // untouched locally
          }
          handledSecs.add(sid);
          const remotelyLocked = Boolean(remoteSec?.locked);
          const id = `sections:${sid}`;
          // Independently replay automation, fills and individual ensemble voices.
          const merged = _cloneJson(remoteSec);
          let collision = false;
          const compare = (base, local, remote, target, key) => {
            if (_deepEqual(local, base)) return;
            if (!_deepEqual(remote, base) && !_deepEqual(remote, local)) collision = true;
            if (local === undefined) delete target[key];
            else Object.defineProperty(target, key, {value:_cloneJson(local), configurable:true, enumerable:true, writable:true});
          };
          for (const key of new Set([...Object.keys(baseContent), ...Object.keys(localContent)])) {
            if (["track_notes","drum_fill_grid","drum_grid"].includes(key)) {
              const a = baseContent[key] || {}, b = localContent[key] || {}, c = remoteContent[key] || {};
              if (_deepEqual(a,b)) continue;
              merged[key] = _cloneJson(c);
              for (const lane of new Set([...Object.keys(a), ...Object.keys(b)])) {
                compare(a[lane], b[lane], c[lane], merged[key], lane);
              }
            } else {
              compare(baseContent[key],localContent[key],remoteContent[key],merged,key);
            }
          }
          const status = remotelyLocked || collision ? "conflict" : _deepEqual(merged,remoteSec) ? "converged" : "safe_replay";
          entries.push({
            id,
            field: "sections",
            subKey: sid,
            label: `段落内容 · ${remoteSec?.label || localSec.label || sid}`,
            status,
            baseValue: _cloneJson(baseSec),
            localValue: merged,
            serverValue: _cloneJson(remoteSec),
            baseDisplay: _formatFieldValue("sections", baseSec),
            localDisplay: _formatFieldValue("sections", localSec),
            serverDisplay: _formatFieldValue("sections", remoteSec),
            choice: _restoreChoice(id, status, remoteSec),
            remotelyLocked,
            reason: remotelyLocked
              ? "服务端已锁定该段落，无法直接覆盖其内容（需先解锁或保留服务端版本）。"
              : status === "safe_replay"
                ? "服务端未修改该段落内容，可安全重放。"
                : status === "converged"
                  ? "服务端该段落内容已与本地一致。"
                  : "两端均修改了该段落的音符/鼓型/歌词，请选择保留哪一版。",
          });
        }
        for (const remoteSec of remoteSecs) {
          const sid = remoteSec.id;
          if (handledSecs.has(sid)) continue;
          const baseSec = baseSecMap.get(sid);
          if (!_deepEqual(_sectionContentWithoutLock(remoteSec), _sectionContentWithoutLock(baseSec))) {
            entries.push({
              id: `remote:sections:${sid}`,
              field: "sections",
              subKey: sid,
              label: `段落内容 · ${remoteSec.label || sid}`,
              status: "remote_only",
              baseValue: _cloneJson(baseSec),
              localValue: _cloneJson(baseSec),
              serverValue: _cloneJson(remoteSec),
              baseDisplay: _formatFieldValue("sections", baseSec),
              localDisplay: "（本地未修改）",
              serverDisplay: _formatFieldValue("sections", remoteSec),
              choice: "server",
              remotelyLocked: Boolean(remoteSec.locked),
              reason: "另一客户端更新了该段落内容，合并时将保留服务端最新版。",
            });
          }
        }
      } else {
        const status = _classifyThreeWay(patch.sections, baseSecs, remoteSecs, isLockedSectionConflict);
        entries.push({
          id: "sections",
          field: "sections",
          subKey: null,
          label: CONFLICT_FIELD_LABELS.sections,
          status,
          baseValue: _cloneJson(baseSecs),
          localValue: _cloneJson(patch.sections),
          serverValue: _cloneJson(remoteSecs),
          baseDisplay: _formatFieldValue("sections", baseSecs),
          localDisplay: _formatFieldValue("sections", patch.sections),
          serverDisplay: _formatFieldValue("sections", remoteSecs),
          choice: _restoreChoice("sections", status, remoteSecs),
          remotelyLocked: isLockedSectionConflict,
          reason: isLockedSectionConflict
            ? "服务端拒绝修改已锁定段落，请保留服务端版本或先单独解锁。"
            : "段落结构或内容存在并发变更，请选择保留哪一版。",
        });
      }
    }

    // 6. Full blueprint replacement (rare)
    if (patch.blueprint) {
      const status = _classifyThreeWay(patch.blueprint, baseBp, remoteBp, isLockedSectionConflict);
      entries.push({
        id: "blueprint",
        field: "blueprint",
        subKey: null,
        label: CONFLICT_FIELD_LABELS.blueprint,
        status,
        baseValue: _cloneJson(baseBp),
        localValue: _cloneJson(patch.blueprint),
        serverValue: _cloneJson(remoteBp),
        baseDisplay: _formatFieldValue("blueprint", baseBp),
        localDisplay: _formatFieldValue("blueprint", patch.blueprint),
        serverDisplay: _formatFieldValue("blueprint", remoteBp),
        choice: _restoreChoice("blueprint", status, remoteBp),
        remotelyLocked: isLockedSectionConflict,
        reason: "整曲蓝图存在并发修改，请选择保留哪一版。",
      });
    }

    const conflictEntries = entries.filter((e) => e.status === "conflict");
    const safeReplayEntries = entries.filter((e) => e.status === "safe_replay");
    const hasSameFieldConflicts = conflictEntries.length > 0;
    const hasNonOverlappingReplays = safeReplayEntries.length > 0;
    const canAutoSafeReplay = Boolean(!variantMismatch && !isLockedSectionConflict && !hasSameFieldConflicts);
    const allResolved = conflictEntries.every((e) => e.choice === "local" || e.choice === "server");

    return {
      projectId: pid,
      expectedVariant,
      baseRevision: baseRev,
      serverRevision: remoteProject.revision,
      serverVariant: remoteProject.active_variant,
      serverResponse,
      serverProject: remoteProject,
      detail: errorDetail || "",
      fetchError: null,
      variantMismatch,
      isLockedSectionConflict,
      entries,
      hasSameFieldConflicts,
      hasNonOverlappingReplays,
      canAutoSafeReplay,
      allResolved,
    };
  }

export function _recomputeConflictFlags(conflict:ConflictModel):void {
    if (!conflict) return;
    const conflictEntries = (conflict.entries || []).filter((e) => e.status === "conflict");
    const safeReplayEntries = (conflict.entries || []).filter((e) => e.status === "safe_replay");
    conflict.hasSameFieldConflicts = conflictEntries.length > 0;
    conflict.hasNonOverlappingReplays = safeReplayEntries.length > 0;
    conflict.canAutoSafeReplay = Boolean(
      !conflict.fetchError &&
        conflict.serverProject &&
        !conflict.variantMismatch &&
        !conflict.isLockedSectionConflict &&
        !conflict.hasSameFieldConflicts
    );
    conflict.allResolved = Boolean(
      !conflict.fetchError &&
        conflict.serverProject &&
        conflictEntries.every((e) => e.choice === "local" || e.choice === "server")
    );
  }

export function _buildResolvedSubmission(conflict:ConflictModel) {
    const outPatch:WireRecord & {section_locks?:Record<string,boolean>} = {};
    const remoteProject = conflict.serverProject;
    const remoteBp = _getBlueprintForVariant(remoteProject, conflict.expectedVariant);

    if (conflict.variantMismatch) {
      const varEntry = conflict.entries.find((e) => e.id === "active_variant");
      if (!varEntry || varEntry.choice === "server") {
        return { adoptServerOnly: true, patch: {}, unlockFirst: null };
      }
      outPatch.active_variant = conflict.expectedVariant;
    }

    let tracksOut = null;
    let sectionsOut = null;

    for (const entry of conflict.entries) {
      if (entry.status !== "safe_replay" && entry.status !== "conflict") continue;
      if (entry.field === "active_variant") continue;
      if (entry.choice !== "local") continue;

      if (CONFLICT_SCALAR_FIELDS.includes(entry.field)) {
        outPatch[entry.field] = _cloneJson(entry.localValue);
      } else if (entry.field === "section_locks" && entry.subKey) {
        if (!outPatch.section_locks) outPatch.section_locks = {};
        outPatch.section_locks[entry.subKey] = Boolean(entry.localValue);
      } else if (entry.field === "tracks_mix") {
        if (entry.subKey) {
          if (!tracksOut) tracksOut = _cloneJson(remoteBp?.tracks_mix || []);
          const idx = tracksOut.findIndex((tr) => tr?.name === entry.subKey);
          if (idx >= 0) tracksOut[idx] = _cloneJson(entry.localValue);
          else tracksOut.push(_cloneJson(entry.localValue));
        } else {
          tracksOut = _cloneJson(entry.localValue);
        }
      } else if (entry.field === "sections") {
        if (entry.subKey) {
          if (!sectionsOut) sectionsOut = _cloneJson(remoteBp?.sections || []);
          const idx = sectionsOut.findIndex((s) => s?.id === entry.subKey);
          if (idx >= 0) {
            const keepLock = Boolean(sectionsOut[idx]?.locked);
            const mergedSec = _cloneJson(entry.localValue);
            mergedSec.locked = keepLock;
            sectionsOut[idx] = mergedSec;
          }
        } else {
          sectionsOut = _cloneJson(entry.localValue);
        }
      } else if (entry.field === "blueprint") {
        outPatch.blueprint = _cloneJson(entry.localValue);
      }
    }

    if (tracksOut) outPatch.tracks_mix = tracksOut;
    if (sectionsOut) outPatch.sections = sectionsOut;

    // Respect P0-07: never combine explicit section_locks unlock with sections/blueprint mutation in one PUT
    let unlockFirst = null;
    if (outPatch.section_locks && (outPatch.sections || outPatch.blueprint)) {
      const remoteLockedIds = new Set((remoteBp?.sections || []).filter((s) => s.locked).map((s) => s.id));
      const unlocks:Record<string,boolean> = {};
      const remainingLocks:Record<string,boolean> = {};
      for (const [sid, val] of Object.entries(outPatch.section_locks)) {
        if (!val && remoteLockedIds.has(sid)) unlocks[sid] = false;
        else remainingLocks[sid] = val;
      }
      if (Object.keys(unlocks).length > 0) {
        unlockFirst = { section_locks: unlocks };
        if (outPatch.active_variant) unlockFirst.active_variant = outPatch.active_variant;
        if (Object.keys(remainingLocks).length > 0) outPatch.section_locks = remainingLocks;
        else delete outPatch.section_locks;
      }
    }

    const hasAnyChange = Object.keys(outPatch).length > 0 || Boolean(unlockFirst);
    return {
      adoptServerOnly: !hasAnyChange,
      patch: outPatch,
      unlockFirst,
    };
  }
