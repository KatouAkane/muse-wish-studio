// Migrated from 273b6ec frontend/studio.js:1098–1294.
import type {Blueprint,ConflictModel,ConflictSummary,Project,SaveContext,SaveQueue,Section,StudioHttpError,WireRecord} from './types.js';
export function createSaveContext():SaveContext {
  const _saveQueue:SaveQueue = {
    projectId: null,
    activeVariant: null,
    baseRevision: null,
    baseSnapshot: null,
    patch: null,
    inFlightPatch: null,
    postResolvePatch: null,
    timer: null,
    inFlight: null,
    lastError: null,
    lastStatus: "idle", // "idle" | "dirty" | "saving" | "failed" | "conflict"
    conflict: null,
    dirty: false,
  };
  return {_viewGen:0,_saveSeq:0,_discardEpoch:0,_confirmedSnapshot:null,_resolveInFlight:null,_tokenPatch:false,_saveQueue};
}
export const CONFLICT_SCALAR_FIELDS = [
    "bpm",
    "key_root",
    "scale_mode",
    "title",
    "language_mode",
    "vocal_gender",
    "mood_x",
    "mood_y",
    "game_loop_mode",
    "ambience_texture",
    "engine_mode", "form_preset", "cover_strength", "time_sig", "master_preset", "automation_lanes", "lora_id", "lora_strength",
  ];

export const CONFLICT_FIELD_LABELS = {
    active_variant: "活动变体 (Active Variant)",
    bpm: "BPM (速度)",
    key_root: "调号 (Key)",
    scale_mode: "调式 (Scale)",
    title: "曲目标题",
    language_mode: "歌唱语种",
    vocal_gender: "人声声线",
    mood_x: "情绪 X (明暗)",
    mood_y: "情绪 Y (能量)",
    game_loop_mode: "游戏无缝循环",
    ambience_texture: "环境底噪",
    engine_mode: "音频引擎", form_preset: "曲式", cover_strength: "引导强度", time_sig: "拍号",
    section_locks: "段落锁定",
    tracks_mix: "混音轨参数",
    sections: "段落乐谱与歌词",
    blueprint: "整曲蓝图",
  };

export function _cloneJson<T>(obj:T):T {
    return obj === undefined || obj === null ? null : JSON.parse(JSON.stringify(obj));
  }

  function _canonicalValue(val:unknown):unknown {
    if (val === null || val === undefined) return null;
    if (Array.isArray(val)) return val.map(_canonicalValue);
    if (typeof val === "object") {
      const out:Record<string,unknown> = {};
      for (const k of Object.keys(val).sort()) {
        if ((val as Record<string,unknown>)[k] !== undefined) out[k] = _canonicalValue((val as Record<string,unknown>)[k]);
      }
      return out;
    }
    return val;
  }

export function _deepEqual(a:unknown,b:unknown):boolean {
    if (a === b) return true;
    return JSON.stringify(_canonicalValue(a)) === JSON.stringify(_canonicalValue(b));
  }

export function _normalizeScalar(field:string,val:unknown) {
    if (val === undefined || val === null) return null;
    if (field === "mood_x" || field === "mood_y" || field === "cover_strength") {
      const n = Number(val);
      return Number.isFinite(n) ? Number(n.toFixed(2)) : null;
    }
    if (field === "bpm") {
      const n = Number(val);
      return Number.isFinite(n) ? Math.round(n) : null;
    }
    if (field === "game_loop_mode") return Boolean(val);
    return val;
  }

export function _isHttp409Error(err:StudioHttpError|null|undefined) {
    return Boolean(err && (err.status === 409 || String(err.message || "").includes("HTTP 409")));
  }

export function _sectionContentWithoutLock(sec:Section):Section|null {
    if (!sec || typeof sec !== "object") return null;
    const copy = _cloneJson(sec);
    delete copy.locked;
    return copy;
  }

export function _formatFieldValue(field:string,val:WireRecord|string|number|boolean|null|undefined):string {
    if (val === undefined || val === null) return "—";
    if (field === "bpm") return `${val} BPM`;
    if (field === "game_loop_mode") return val ? "ON (开启)" : "OFF (关闭)";
    if (field === "mood_x" || field === "mood_y") {
      const n = Number(val);
      return Number.isFinite(n) ? n.toFixed(2) : String(val);
    }
    if (field === "section_locks") return val ? "已锁定 (Locked)" : "未锁定 (Unlocked)";
    if (field === "tracks_mix") {
      if (Array.isArray(val)) return `${val.length} 条混音轨`;
      if (val && typeof val === "object") {
        const g = Number(val.gain_db ?? 0);
        const p = Number(val.pan ?? 0);
        const rev = Math.round(Number(val.reverb_send ?? 0) * 100);
        const duck = Math.round(Number(val.sidechain_duck ?? 0) * 100);
        const panStr = Math.abs(p) < 0.05 ? "C" : p < 0 ? `L${Math.round(-p * 100)}` : `R${Math.round(p * 100)}`;
        return `${val.name || "track"}: ${g >= 0 ? "+" : ""}${g.toFixed(1)}dB · Pan ${panStr} · Rev ${rev}% · Duck ${duck}%${val.mute ? " · MUTE" : ""}${val.solo ? " · SOLO" : ""}`;
      }
    }
    if (field === "sections") {
      if (Array.isArray(val)) return `${val.length} 个段落`;
      if (val && typeof val === "object") {
        const melN = Array.isArray(val.melody_notes) ? val.melody_notes.length : 0;
        const lyrN = Array.isArray(val.lyrics_lines) ? val.lyrics_lines.length : 0;
        const drumHits = Object.values(val.drum_grid || {}).reduce<number>(
          (acc, steps) => acc + (Array.isArray(steps) ? steps.filter(Boolean).length : 0),
          0
        );
        return `${val.label || val.id || "section"} (移调 ${Number(val.key_offset_semitones || 0)} · 过门 ${Object.keys(val.drum_fill_grid || {}).length} · 扩展轨 ${Object.keys(val.track_notes || {}).length} · ${val.bars || 4}B · 旋律${melN}音 · 鼓点${drumHits} · 歌词${lyrN}行${val.locked ? " · 锁定" : ""})`;
      }
    }
    if (field === "blueprint") {
      return val && typeof val === "object"
        ? `${val.title || "Untitled"} (${val.bpm} BPM · ${val.key_root} ${val.scale_mode})`
        : String(val);
    }
    return String(val);
  }

export function _readProjectScalar(project:Project,bp:Blueprint,field:string) {
    if (field === "engine_mode") return _normalizeScalar(field, project?.engine_mode);
    return _normalizeScalar(field, bp?.[field]);
  }

export function _getBlueprintForVariant(project:Project,variantKey:string):Blueprint|null {
    if (!project) return null;
    if (variantKey && project.active_variant && project.active_variant !== variantKey) {
      return project.variants?.[variantKey] || project.blueprint || null;
    }
    return project.blueprint || project.variants?.[variantKey] || null;
  }

export function _summarizeConflictForApi(conflict:ConflictModel):ConflictSummary|null {
    if (!conflict) return null;
    return {
      projectId: conflict.projectId,
      expectedVariant: conflict.expectedVariant,
      baseRevision: conflict.baseRevision,
      serverRevision: conflict.serverRevision,
      serverVariant: conflict.serverVariant,
      detail: conflict.detail,
      fetchError: conflict.fetchError,
      variantMismatch: Boolean(conflict.variantMismatch),
      isLockedSectionConflict: Boolean(conflict.isLockedSectionConflict),
      hasSameFieldConflicts: Boolean(conflict.hasSameFieldConflicts),
      hasNonOverlappingReplays: Boolean(conflict.hasNonOverlappingReplays),
      canAutoSafeReplay: Boolean(conflict.canAutoSafeReplay),
      allResolved: Boolean(conflict.allResolved),
      entries: (conflict.entries || []).map((e) => ({
        id: e.id,
        field: e.field,
        subKey: e.subKey || null,
        label: e.label,
        status: e.status,
        baseValue: _cloneJson(e.baseValue),
        localValue: _cloneJson(e.localValue),
        serverValue: _cloneJson(e.serverValue),
        baseDisplay: e.baseDisplay,
        localDisplay: e.localDisplay,
        serverDisplay: e.serverDisplay,
        choice: e.choice,
        remotelyLocked: Boolean(e.remotelyLocked),
        reason: e.reason || "",
      })),
    };
  }

export function _mergePatchPayload(base:WireRecord|null,incoming:WireRecord|null):WireRecord {
    const merged:WireRecord = { ...(base || {}), ...(incoming || {}) };
    if (base?.section_locks || incoming?.section_locks) {
      merged.section_locks = { ...(base?.section_locks || {}), ...(incoming?.section_locks || {}) };
    }
    return merged;
  }
