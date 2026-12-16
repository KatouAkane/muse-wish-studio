import type { StudioRuntime } from '../runtime.js';
import type { InteractionPorts } from './ports.js';
import type { WireRecord } from '../types.js';

export function installModals(scope: StudioRuntime): Pick<InteractionPorts, "openModal" | "closeModal" | "openPlusBridgeModal" | "openRewishModal" | "openEnginesModal" | "freeGpuVram" | "setGpuIdlePolicy" | "refreshEnginesModalContent" | "renderExportModalContent"> {
  const { state, global } = scope;
  const {document} = global;
  const {byId} = scope;
  const escapeHtml = (...args: Parameters<StudioRuntime["escapeHtml"]>) => scope.escapeHtml(...args);
  const t = (...args: Parameters<StudioRuntime["t"]>) => scope.t(...args);
  const getBlueprint = (...args: Parameters<StudioRuntime["getBlueprint"]>) => scope.getBlueprint(...args);
  const showToast = (...args: Parameters<StudioRuntime["showToast"]>) => scope.showToast(...args);
  const apiRequest = (...args: Parameters<StudioRuntime["apiRequest"]>) => scope.apiRequest(...args);
  const scheduleBlueprintSave = (...args: Parameters<StudioRuntime["scheduleBlueprintSave"]>) => scope.scheduleBlueprintSave(...args);
  const renderEngineCapsule = (...args: Parameters<StudioRuntime["renderEngineCapsule"]>) => scope.renderEngineCapsule(...args);

  // ====================================================================
  // 10. Modals (Plus Co-Producer Bridge, Local Re-Wish, 3-Core Engines, Export)
  // ====================================================================

  function openModal(id: string) {
    const el = byId(id);
    if (el) el.hidden = false;
  }

  function closeModal(id: string) {
    const el = byId(id);
    if (el) el.hidden = true;
  }

  function openPlusBridgeModal() {
    const bp = getBlueprint();
    const sel = byId("plus-section-select");
    if (sel && bp) {
      sel.innerHTML = `<option value="">${escapeHtml(t("allSectionsOpt"))}</option>`;
      for (const sec of bp.sections || []) {
        const opt = document.createElement("option");
        opt.value = sec.id;
        opt.textContent = `[${sec.kind}] ${sec.label}${sec.locked ? " " : ""}`;
        sel.appendChild(opt);
      }
    }
    openModal("modal-plus-bridge");
  }

  function openRewishModal(sectionId: string, prefillInstruction = "") {
    const bp = getBlueprint();
    const sec = bp?.sections?.find((s) => s.id === sectionId);
    if (!sec) return;
    if (sec.locked) {
      showToast("Section is locked; unlock before re-wishing.", "warn");
      return;
    }
    state.rewishTargetSectionId = sectionId;
    const banner = byId("rewish-target-banner");
    if (banner) {
      banner.textContent = `[${sec.kind}] ${sec.label} · ${sec.bars} Bars · Current Energy ${Math.round(sec.energy * 100)}%`;
    }
    const inst = byId("rewish-instruction");
    if (inst) inst.value = prefillInstruction;
    const delta = byId("rewish-energy-delta");
    const deltaVal = byId("rewish-energy-val");
    if (delta) delta.value = "0";
    if (deltaVal) deltaVal.textContent = "Auto";
    const chordsInp = byId("rewish-chords-input");
    if (chordsInp) chordsInp.value = "";
    const lyrInp = byId("rewish-lyrics-input");
    if (lyrInp) lyrInp.value = "";
    openModal("modal-rewish");
  }

  async function openEnginesModal() {
    const select = byId("repaint-section");
    if (select) {
      select.innerHTML = "";
      for (const sec of getBlueprint()?.sections || []) {
        if (!sec.locked) select.add(new Option(sec.label,sec.id,false,sec.id === state.activeSectionId));
      }
    }
    openModal("modal-engines");
    await refreshEnginesModalContent();
  }

  async function freeGpuVram() {
    try {
      const res = await apiRequest("/api/engines/free-vram", { method: "POST", body: {} });
      state.enginesStatus = res;
      if (res?.instrument_catalog) {
        state.instrumentCatalog = res.instrument_catalog;
      }
      renderEngineCapsule();
      await refreshEnginesModalContent(true);
      const evicted = res?.free_result?.evicted_model;
      const freeGb = res?.core2_local_gpu_worker?.vram_free_gb ?? res?.free_result?.vram_free_gb;
      if (res?.free_result?.online === false) {
        showToast(t("gpuOfflineHint"), "warn", 2600);
      } else {
        showToast(
          evicted
            ? `Evicted ${evicted} · Free VRAM: ${freeGb ?? "—"} GB`
            : `GPU VRAM cache cleared · Free VRAM: ${freeGb ?? "—"} GB`,
          "info",
          2600
        );
      }
      return res;
    } catch (err) {
      showToast(`VRAM release failed: ${err.message}`, "error", 3200);
      return null;
    }
  }

  async function setGpuIdlePolicy(idleUnloadSec: number | string) {
    try {
      const res = await apiRequest("/api/engines/idle-policy", {
        method: "POST",
        body: { idle_unload_sec: Number(idleUnloadSec) },
      });
      state.enginesStatus = res;
      renderEngineCapsule();
      await refreshEnginesModalContent(true);
      showToast(
        Number(idleUnloadSec) > 0
          ? `GPU Idle Auto-Unload: ${Number(idleUnloadSec)}s`
          : `${t("gpuIdleOff")}`,
        "info",
        2200
      );
      return res;
    } catch (err) {
      showToast(`Failed to update GPU idle policy: ${err.message}`, "error", 3000);
      return null;
    }
  }

  async function refreshEnginesModalContent(skipFetch = false) {
    if (!skipFetch) {
      try {
        state.enginesStatus = await apiRequest("/api/engines/status");
        if (state.enginesStatus?.instrument_catalog) {
          state.instrumentCatalog = state.enginesStatus.instrument_catalog;
        }
      } catch (_e) {}
    }
    renderEngineCapsule();

    const vramPanel = byId("gpu-vram-panel");
    const grid = byId("engines-status-grid");
    const poolBox = byId("pool-health-box");
    const engs = state.enginesStatus?.engines || {};
    const gpu = state.enginesStatus?.core2_local_gpu_worker || {};
    const activeMode = state.currentProject?.engine_mode || "symbolic_whitebox";
    const info=state.enginesStatus;
    const label=byId("tier-recommend"), picker=byId("engine-tier");
    if(label) label.textContent="AI 模型显存 · "+(info?.hardware_gb||0)+" GB / 推荐 Tier "+(info?.recommended_tier??0);
    if(picker) picker.value=String(info?.providers?.tier??-1);
    for(const [id,key] of [["gpu_token","gpu"],["llm_key","llm"]] as const){
      const input=byId(id);
      if(input) input.placeholder=info?.providers?.[key]?.mask||"尚未配置";
    }

    if (vramPanel) {
      if (!gpu.online) {
        vramPanel.innerHTML = `
          <div class="gpu-vram-top">
            <div class="gpu-vram-title"><span class="status-led warn"></span><span>Core 2 Local GPU (:8019)</span></div>
            <span class="engine-tag standby">OFFLINE</span>
          </div>
          <div class="engine-desc">${escapeHtml(t("gpuOfflineHint"))}</div>
        `;
      } else {
        const totalGb = Number(gpu.vram_total_gb || 8.0);
        const freeGb = Number(gpu.vram_free_gb ?? totalGb);
        const usedGb = Math.max(0, totalGb - freeGb);
        const usedPct = totalGb > 0 ? Math.min(100, Math.round((usedGb / totalGb) * 100)) : 0;
        const allocMb = Number(gpu.vram_allocated_mb || 0);
        const resident = gpu.active_loaded_model || t("gpuModelEmpty");
        const idleSec = Number(gpu.idle_unload_sec ?? 180);
        const remSec = gpu.idle_remaining_sec != null ? ` (${Math.round(Number(gpu.idle_remaining_sec))}s left)` : "";
        const idleChoices = [60, 180, 600, 0];
        const selectOpts = idleChoices
          .map((sec) => {
            const label = sec === 0 ? t("gpuIdleOff") : `${sec}s (${Math.round(sec / 60)} min)`;
            return `<option value="${sec}" ${Math.round(idleSec) === sec ? "selected" : ""}>${escapeHtml(label)}</option>`;
          })
          .join("");

        vramPanel.innerHTML = `
          <div class="gpu-vram-top">
            <div class="gpu-vram-title">
              <span class="status-led ok"></span>
              <span>${escapeHtml(gpu.device_name || "Local CUDA GPU")} (:8019)</span>
            </div>
            <div class="gpu-vram-actions">
              <label style="font-size:11px;color:var(--text-secondary);display:inline-flex;align-items:center;gap:4px">
                <span>${escapeHtml(t("gpuIdleLabel"))}:</span>
                <select id="gpu-idle-policy-select" class="strip-inst-select" style="width:auto;min-width:116px;height:22px;padding:1px 8px">
                  ${selectOpts}
                </select>
              </label>
              <button id="btn-free-gpu-vram" type="button" class="btn-subtle btn-xs" style="border-color:var(--aurora-cyan);color:var(--aurora-cyan)">
                ${escapeHtml(t("freeVramBtn"))}
              </button>
            </div>
          </div>
          <div class="gpu-vram-meter">
            <div class="gpu-vram-meter-fill ${usedPct >= 75 ? "high" : ""}" style="width:${usedPct}%"></div>
          </div>
          <div class="gpu-vram-meta">
            <span>Resident: <strong>${escapeHtml(resident)}</strong>${escapeHtml(remSec)}</span>
            <span>${escapeHtml(t("aiVramLabel"))}: <strong>${allocMb.toFixed(1)} MB</strong> · Free: <strong>${freeGb.toFixed(2)} / ${totalGb.toFixed(2)} GB</strong> (${100 - usedPct}% free)</span>
          </div>
        `;

        vramPanel.querySelector<HTMLElement>("#btn-free-gpu-vram")?.addEventListener("click", () => {
          freeGpuVram();
        });
        vramPanel.querySelector<HTMLElement>("#gpu-idle-policy-select")?.addEventListener("change", (ev) => {
          setGpuIdlePolicy(Number((ev.target as HTMLInputElement)?.value || 0));
        });
      }
    }

    if (grid) {
      grid.innerHTML = "";
      for (const [eid, spec] of Object.entries(engs as Record<string, WireRecord>)) {
        const card = document.createElement("div");
        card.className = `engine-card ${eid === activeMode ? "selected" : ""}`;
        card.innerHTML = `
          <div class="engine-card-head">
            <span>${escapeHtml(spec.display_name || eid)}</span>
            <span class="engine-tag ${spec.ready ? "" : "standby"}">${spec.ready ? "READY" : "STANDBY"}</span>
          </div>
          <div class="engine-desc">${escapeHtml(spec.license)} · ${escapeHtml(spec.core_tier)} · AI 模型显存 ${spec.min_vram_gb || 0} GB</div>
          <div class="engine-desc">${escapeHtml(spec.notes || "")}</div>
        `;
        card.addEventListener("click", () => {
          if(spec.core_tier==="remote_gpu" && !spec.ready) return showToast("请先配置远程节点","warn");
          if (state.currentProject) {
            state.currentProject.engine_mode = eid;
            renderEngineCapsule();
            scheduleBlueprintSave({ engine_mode: eid });
            refreshEnginesModalContent();
            showToast(`Engine mode set to ${spec.display_name || eid}`, "info", 2000);
          }
        });
        grid.appendChild(card);
      }
    }

    if (poolBox) {
      const ph = state.enginesStatus?.model_routing?.pool_health || {};
      const c3 = state.enginesStatus?.core3_cloud_slots || {};
      const slotNames = Object.keys(c3).join(", ") || "lyria_3_5_slot, minimax_music_slot";
      poolBox.innerHTML = `
        <div><strong>Prism Quota Telemetry:</strong> Gemini ${ph.gemini_weekly_remaining_pct ?? "—"}% · 3p Pool ${ph["3p_weekly_remaining_pct"] ?? "—"}% · 3p Guard Locked: <strong>${Boolean(ph["3p_guard_locked"])}</strong></div>
        <div style="margin-top:4px"><strong>Core 3 BYOK Slots (Interface Only):</strong> ${escapeHtml(slotNames)}</div>
      `;
    }
  }

  function renderExportModalContent(res: WireRecord) {
    const banner = byId("export-summary-banner");
    const grid = byId("export-links-grid");
    if (!grid) return;
    const urls = res?.download_urls || state.artifactUrls || {};
    const qa = res?.project?.qa_report || state.currentProject?.qa_report || {};
    const manifestCount = res?.export_result?.manifest?.length || 0;

    if (banner) {
      const zipBlocked = Boolean(res?.export_result?.release_zip_blocked);
      const origBlocked = Boolean(res?.export_result?.originality_blocked);
      if (zipBlocked && res?.export_result?.originality_status === "review_required") {
        banner.textContent = `Exported ${manifestCount} diagnostic files · Reference StyleDNA unavailable · Originality review required before release`;
      } else if (zipBlocked && origBlocked) {
        banner.textContent = `Exported ${manifestCount} diagnostic files · Originality COLLISION on active variant · Release ZIP withheld (switch variant or reroll melody)`;
      } else if (zipBlocked) {
        banner.textContent = `Exported ${manifestCount} diagnostic files · Gate QA FAILED (${qa.overall_score ?? "—"}/100) · Release ZIP withheld until all 5 gates pass`;
      } else {
        banner.textContent = `Exported ${manifestCount} files · Gate QA ${qa.passed ? "PASS" : "CHECK"} (${qa.overall_score ?? "—"}/100) · MIT Commercial Clean-Room`;
      }
    }

    const items = [
      { key: "bundle_zip", label: "完整分轨发布包 (.ZIP)", featured: true },
      { key: "export_master_wav", label: "母带音频 (master.wav)" },
      { key: "musicxml", label: "MusicXML · score.musicxml" },
      { key: "lrc", label: "逐词字幕 · lyrics.lrc" },
      { key: "storyboard", label: "节拍分镜 · beat_grid_storyboard.json" },
      { key: "provenance_json", label: "发行溯源 · COMMERCIAL_PROVENANCE.json" },
      { key: "midi", label: "多轨 SMF MIDI (song.mid)" },
      { key:"lead_sheet_svg",label:"矢量领唱谱 SVG",openTab:true },
      { key:"lead_sheet_html",label:"可打印双模领唱谱 HTML",openTab:true },
      { key: "lyric_card_html", label: "旋转黑胶歌词卡 (lyric_card.html)", openTab: true },
      { key: "blueprint_json", label: "白盒工程蓝图 (blueprint.json)" },
      { key: "prompt_tags_txt", label: "引擎标签文本 (prompt_tags.txt)" },
      { key: "qa_report_json", label: "5-Gate 质检报告 (qa_report.json)" },
    ];

    grid.innerHTML = items
      .filter((it) => Boolean(urls[it.key]))
      .map((it) => {
        const href = urls[it.key];
        const attr = it.openTab ? 'target="_blank" rel="noopener"' : "download";
        return `<a class="export-link-card ${it.featured ? "featured" : ""}" href="${escapeHtml(href)}" ${attr}><span>${escapeHtml(it.label)}</span><span>↗</span></a>`;
      })
      .join("");
  }

  return { openModal, closeModal, openPlusBridgeModal, openRewishModal, openEnginesModal, freeGpuVram, setGpuIdlePolicy, refreshEnginesModalContent, renderExportModalContent };
}
