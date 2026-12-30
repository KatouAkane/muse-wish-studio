import type { StudioRuntime } from '../runtime.js';
import type { InteractionPorts } from './ports.js';
import type { WireRecord } from '../types.js';

export function installProjectView(scope: StudioRuntime): Pick<InteractionPorts, "applyI18nToStaticDom" | "populatePacksSelect" | "populatePersonasSelect" | "populateProjectsSelect" | "renderTopBarState" | "renderEngineCapsule" | "renderVariantCards" | "renderStylePullSheet" | "renderHumMotifCard" | "renderSectionPills" | "renderStructureTab"> {
  const { global, state, synth } = scope;
  const {document} = global;
  const {byId} = scope;
  const midiToNoteName = (...args: Parameters<StudioRuntime["midiToNoteName"]>) => scope.midiToNoteName(...args);
  const escapeHtml = (...args: Parameters<StudioRuntime["escapeHtml"]>) => scope.escapeHtml(...args);
  const formatDuration = (...args: Parameters<StudioRuntime["formatDuration"]>) => scope.formatDuration(...args);
  const t = (...args: Parameters<StudioRuntime["t"]>) => scope.t(...args);
  const getBlueprint = (...args: Parameters<StudioRuntime["getBlueprint"]>) => scope.getBlueprint(...args);
  const showToast = (...args: Parameters<StudioRuntime["showToast"]>) => scope.showToast(...args);
  const scheduleBlueprintSave = (...args: Parameters<StudioRuntime["scheduleBlueprintSave"]>) => scope.scheduleBlueprintSave(...args);
  const switchVariant = (...args: Parameters<StudioRuntime["switchVariant"]>) => scope.switchVariant(...args);
  const auditionVariant = (...args: Parameters<StudioRuntime["auditionVariant"]>) => scope.auditionVariant(...args);
  const toggleSectionLock = (...args: Parameters<StudioRuntime["toggleSectionLock"]>) => scope.toggleSectionLock(...args);
  const updateCopilotUndoButton = (...args: Parameters<StudioRuntime["updateCopilotUndoButton"]>) => scope.updateCopilotUndoButton(...args);
  const directorCall = (...args: Parameters<StudioRuntime["directorCall"]>) => scope.directorCall(...args);
  const startPlayback = (...args: Parameters<StudioRuntime["startPlayback"]>) => scope.startPlayback(...args);
  const updateTransportUI = (...args: Parameters<StudioRuntime["updateTransportUI"]>) => scope.updateTransportUI(...args);
  const openRewishModal = (...args: Parameters<StudioRuntime["openRewishModal"]>) => scope.openRewishModal(...args);
  const selectSection = (...args: Parameters<StudioRuntime["selectSection"]>) => scope.selectSection(...args);
  const iconMarkup = (...args: Parameters<StudioRuntime["iconMarkup"]>) => scope.iconMarkup(...args);
  const icon = (...args: Parameters<StudioRuntime["icon"]>) => scope.icon(...args);
  const barLength = (...args: Parameters<StudioRuntime["barLength"]>) => scope.barLength(...args);
  const contour = (...args: Parameters<StudioRuntime["contour"]>) => scope.contour(...args);
  const drawWaveform = (...args: Parameters<StudioRuntime["drawWaveform"]>) => scope.drawWaveform(...args);
  const paintSeek = (...args: Parameters<StudioRuntime["paintSeek"]>) => scope.paintSeek(...args);
  const optionsFor = (...args: Parameters<StudioRuntime["optionsFor"]>) => scope.optionsFor(...args);
  const chordColors = (...args: Parameters<StudioRuntime["chordColors"]>) => scope.chordColors(...args);

  // ====================================================================
  // 9. DOM Renderers
  // ====================================================================

  function applyI18nToStaticDom() {
    document.querySelectorAll<HTMLElement>("[data-i18n]").forEach((el) => {
      const key = el.getAttribute("data-i18n");
      if (key) el.textContent = t(key);
    });
    document.querySelectorAll<HTMLElement>("[data-i18n-placeholder]").forEach((el) => {
      const key = el.getAttribute("data-i18n-placeholder");
      if (key) el.setAttribute("placeholder", t(key));
    });
    document.querySelectorAll<HTMLElement>("[data-i18n-title]").forEach((el) => {
      const key = el.getAttribute("data-i18n-title");
      if (key) el.setAttribute("title", t(key));
    });
    document.querySelectorAll<HTMLElement>(".lang-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.lang === state.uiLang);
    });
  }

  function populatePacksSelect() {
    const sel = byId("wish-pack");
    if (!sel) return;
    const prev = sel.value;
    sel.innerHTML = `<option value="">${escapeHtml(t("autoPackOpt"))}</option>`;
    for (const p of state.packs) {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = `${p.name} (${p.default_bpm} BPM)`;
      sel.appendChild(opt);
    }
    if (prev) sel.value = prev;
  }

  function populatePersonasSelect(selectedId: string | null = null) {
    const sel = byId("persona-select");
    if (!sel) return;
    const prev = selectedId ?? sel.value;
    sel.innerHTML = `<option value="">${escapeHtml(t("noPersonaOpt"))}</option>`;
    for (const dna of state.personas) {
      const opt = document.createElement("option");
      opt.value = dna.id;
      opt.textContent = `${dna.name} (${dna.bpm} BPM · ${dna.key_root})`;
      sel.appendChild(opt);
    }
    if (prev) sel.value = prev;
  }

  function populateProjectsSelect() {
    const sel = byId("project-select");
    if (!sel) return;
    sel.innerHTML = "";
    if (!state.projects.length) {
      const opt = document.createElement("option");
      opt.value = "__sandbox__";
      opt.textContent = getBlueprint()?.title || "合成示例";
      sel.appendChild(opt);
      return;
    }
    for (const p of state.projects) {
      const opt = document.createElement("option");
      opt.value = p.project_id;
      opt.textContent = `${p.title} (${p.bpm} BPM · ${p.key_root})`;
      sel.appendChild(opt);
    }
    if (state.currentProject && !state.currentProject.isSandbox) {
      sel.value = state.currentProject.project_id;
    }
  }

  function renderTopBarState() {
    const bp = getBlueprint();
    if (!bp) return;

    const sig = byId("time-signature");
    if (sig) sig.textContent = bp.time_sig || "4/4";
    drawWaveform(bp);
    paintSeek((state.transport.globalBeat || 0)*60/bp.bpm);
    const bpmEl = byId("global-bpm");
    if (bpmEl && document.activeElement !== bpmEl) bpmEl.value = String(bp.bpm);
    const keyEl = byId("global-key");
    if (keyEl) keyEl.value = bp.key_root;
    const scaleEl = byId("global-scale");
    if (scaleEl) scaleEl.value = bp.scale_mode;

    const glBtn = byId("btn-game-loop");
    if (glBtn) glBtn.classList.toggle("active", Boolean(bp.game_loop_mode));

    const sandboxBadge = byId("sandbox-indicator");
    if (sandboxBadge) sandboxBadge.hidden = !state.currentProject?.isSandbox;

    const project = byId("project-select");
    if (project) {
      if (state.currentProject?.isSandbox && !project.options?.length) populateProjectsSelect();
      project.title = bp.title;
      project.setAttribute?.("aria-label", "当前工程 · " + bp.title);
    }
    const titlePill = byId("stage-song-title");
    if (titlePill) titlePill.textContent = bp.title;
    const statPill = byId("stage-song-stats");
    if (statPill) {
      const bars = bp.total_bars || bp.sections.reduce((acc, s) => acc + Number(s.bars || 4), 0);
      const dur = (bars * barLength(bp) * 60) / Math.max(48, bp.bpm);
      const trackCount = Array.isArray(bp.tracks_mix) ? bp.tracks_mix.length : 5;
      statPill.textContent = `${trackCount} Tracks · ${bars} Bars · ${formatDuration(dur)} · ${bp.language_mode}`;
    }

    const dockLbl = byId("toggle-dock-label");
    if (dockLbl) dockLbl.textContent = state.dockCollapsed ? t("expandDockBtn") : t("toggleDockBtn");
    const audBtn = byId("btn-auto-audition");
    const audIcon = byId("auto-audition-icon");
    if (audBtn) audBtn.classList.toggle("active", state.autoAudition);
    if (audIcon) audIcon.innerHTML = iconMarkup(state.autoAudition ? "speaker" : "mute");
    updateCopilotUndoButton();

    const covEl = byId("engine-cover-strength");
    const covValEl = byId("engine-cover-strength-val");
    const covNum = Number(bp.cover_strength ?? 0.68);
    if (covEl && document.activeElement !== covEl) covEl.value = String(covNum);
    if (covValEl) covValEl.textContent = `${Math.round(covNum * 100)}%`;

    updateTransportUI();
  }

  function renderEngineCapsule() {
    const choice=byId("byok-choice");
    if(choice)choice.hidden=!state.enginesStatus?.providers?.llm?.configured;
    const led = byId("engine-led");
    const txt = byId("engine-capsule-text");
    const mode = state.currentProject?.engine_mode || "symbolic_whitebox";
    const gpuWorker = state.enginesStatus?.core2_local_gpu_worker || {};
    const gpuOnline = Boolean(gpuWorker.online);
    if (led) {
      led.className = `status-led ${gpuOnline ? "ok" : "offline"}`;
    }
    if (txt) {
      const labelMap = {
        symbolic_whitebox: "Core 1 · White-Box",
        ace_step_1_5: "Core 2 · ACE-Step",
        openvoice_v2: "Core 2 · OpenVoice",
        cosyvoice_2: "Core 2 · CosyVoice",
      };
      const baseLabel = labelMap[mode] || mode;
      const allocMb = Number(gpuWorker.vram_allocated_mb || 0);
      const vram = gpuOnline && gpuWorker.active_loaded_model && allocMb > 64
        ? `${(allocMb / 1024).toFixed(1)}G` : "";
      const capsule = byId("btn-engine-capsule");
      const details = `${baseLabel} · ${t("aiVramLabel")}${vram ? " " + vram : ""}`;
      if (capsule) {
        capsule.title = details;
        capsule.setAttribute?.("aria-label", details);
      }
      txt.textContent = gpuOnline ? (vram ? `GPU ${vram}` : "已连接") : "离线";
    }
  }

  function renderVariantCards() {
    const grid = byId("variant-cards");
    const badge = byId("active-variant-badge");
    if (!grid) return;
    const variants = state.currentProject?.variants || {};
    const activeV = state.currentProject?.active_variant || "A";
    if (badge) badge.textContent = `Active: ${activeV}`;

    grid.innerHTML = "";
    for (const vKey of ["A", "B", "C"]) {
      const vbp = variants[vKey];
      if (!vbp) continue;
      const firstVocalSec = (vbp.sections || []).find((s) => s.kind === "Verse" || s.kind === "Chorus") || vbp.sections?.[0];
      const chordsPreview = (firstVocalSec?.chords || []).slice(0, 4).map((c) => c.symbol).join(" ");

      const card = document.createElement("div");
      card.className = `variant-card ${vKey === activeV ? "active" : ""}`;
      card.dataset.variant = vKey;
      card.innerHTML = `
        <div class="variant-top">
          <span class="variant-key">Var ${vKey}</span>
          <button type="button" class="variant-audition-btn" data-audition-variant="${vKey}">${escapeHtml(t("auditionBtn"))}</button>
        </div>
        <div class="variant-meta">${vbp.bpm} BPM · ${escapeHtml(vbp.key_root)}</div>
        <div class="variant-chords" title="${escapeHtml(chordsPreview)}">${escapeHtml(chordsPreview || "—")}</div>
      `;
      card.addEventListener("click", (ev) => {
        if ((ev.target as HTMLInputElement).closest("[data-audition-variant]")) return;
        switchVariant(vKey);
      });
      card.querySelector<HTMLElement>("[data-audition-variant]")?.addEventListener("click", (ev) => {
        ev.stopPropagation();
        auditionVariant(vKey);
      });
      grid.appendChild(card);
    }
  }

  function renderStylePullSheet(dna: WireRecord | null) {
    const box = byId("style-pullsheet");
    if (!box) return;
    if (!dna) {
      box.hidden = true;
      return;
    }
    box.hidden = false;
    const chords = (dna.chord_progression_degrees || []).join(" → ") || "Imaj7 → vim7 → IVmaj7 → V7";
    const warmPct = Math.round(Number(dna.spectral_warmth || 0.5) * 100);
    const airPct = Math.round(Number(dna.spectral_air || 0.5) * 100);
    const groovePct = Math.round(Number(dna.groove_density || 0.5) * 100);
    const harmPct = Math.round(Number(dna.harmonic_complexity || 0.5) * 100);

    box.innerHTML = `
      <h4>${escapeHtml(dna.name)}</h4>
      <ul>
        <li><strong>${dna.bpm} BPM</strong> · ${escapeHtml(dna.key_root)} ${escapeHtml(dna.scale_mode)} · Swing ${Math.round((dna.swing_ratio || 0) * 100)}%</li>
        <li>Chords: <code>${escapeHtml(chords)}</code></li>
        <li>5-gram Originality Guard: <strong>ACTIVE</strong></li>
      </ul>
      <div class="dna-bars">
        <div class="dna-bar-item">Warmth ${warmPct}%<div class="dna-bar-track"><div class="dna-bar-fill" style="width:${warmPct}%"></div></div></div>
        <div class="dna-bar-item">Air ${airPct}%<div class="dna-bar-track"><div class="dna-bar-fill" style="width:${airPct}%"></div></div></div>
        <div class="dna-bar-item">Groove ${groovePct}%<div class="dna-bar-track"><div class="dna-bar-fill" style="width:${groovePct}%"></div></div></div>
        <div class="dna-bar-item">Harmony ${harmPct}%<div class="dna-bar-track"><div class="dna-bar-fill" style="width:${harmPct}%"></div></div></div>
      </div>
    `;
  }

  function renderHumMotifCard(motif: WireRecord | null) {
    const box = byId("hum-motif-card");
    if (!box) return;
    if (!motif) {
      box.hidden = true;
      return;
    }
    box.hidden = false;
    box.innerHTML = `
      <div><strong>Motif:</strong> ${motif.note_count} notes · ${motif.bpm} BPM · ${escapeHtml(motif.detected_key)} ${escapeHtml(motif.detected_scale)}</div>
      <div class="mono" style="margin-top:3px;color:var(--aurora-cyan)">${escapeHtml(motif.pattern_dsl || "")}</div>
    `;
  }

  function renderSectionPills() {
    const bp = getBlueprint();
    const sections = bp?.sections || [];
    for (const containerId of ["lyrics-section-pills", "roll-section-pills"]) {
      const wrap = byId(containerId);
      if (!wrap) continue;
      wrap.innerHTML = "";
      for (const sec of sections) {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = `sec-pill ${sec.id === state.activeSectionId ? "active" : ""} ${sec.locked ? "locked" : ""}`;
        btn.textContent = `[${sec.kind}] ${sec.label}`;
        btn.addEventListener("click", () => selectSection(sec.id));
        wrap.appendChild(btn);
      }
    }
  }

  // --- TAB 1: Structure & Clickable Chords ---
  function renderStructureTab() {
    const bp = getBlueprint();
    const grid = byId("sections-grid");
    const arcWrap = byId("energy-arc-wrap");
    if (!bp || !grid) return;

    if (arcWrap) {
      arcWrap.innerHTML = bp.sections
        .map((s) => {
          const pct = Math.max(18, Math.round(Number(s.energy || 0.5) * 100));
          return `<div class="arc-bar" style="height:${pct}%" title="${escapeHtml(s.label)}: ${pct}%"></div>`;
        })
        .join("");
    }

    grid.innerHTML = "";
    for (const sec of bp.sections) {
      const energyPct = Math.round(Number(sec.energy || 0.5) * 100);
      const card = document.createElement("article");
      card.className = `section-card ${sec.locked ? "locked-card" : ""} ${state.transport.playingSectionId === sec.id ? "playing-now" : ""}`;
      card.dataset.sectionId = sec.id;
      card.dataset.kind = sec.kind;

      const lyricPreview = (sec.lyrics_lines || []).length
        ? escapeHtml(sec.lyrics_lines.join(" / "))
        : escapeHtml("（器乐呼吸 / Instrumental）");

      const keyOffset = Number(sec.key_offset_semitones || 0);
      const keyBadgeHtml = keyOffset !== 0
        ? `<span class="sec-kind-badge" style="color:var(--aurora-amber)" title="Key Modulation">${keyOffset > 0 ? `+${keyOffset}` : keyOffset} 半音</span>`
        : "";
      const fillBadgeHtml = sec.has_drum_fill
        ? `<span class="sec-bars-meta" title="Final-bar Drum Fill">Fill</span>`
        : "";
      const canDeleteSec = !sec.locked && bp.sections.length > 1;

      card.innerHTML = `
        <div class="sec-card-head">
          <div class="sec-title-group">
            <span class="sec-kind-badge ${escapeHtml(sec.kind)}">${escapeHtml(sec.kind)}</span>
            <span class="sec-name">${escapeHtml(sec.label)}</span>
            <span class="sec-bars-meta">${Number(sec.bars || 4)}B</span>
            ${keyBadgeHtml}
            ${fillBadgeHtml}
            <select class="comping-select" aria-label="伴奏织体 Comping" ${sec.locked?"disabled":""}>
              ${optionsFor({auto:"自动织体",sustained_pad:"温暖铺底",piano_arpeggio:"钢琴琶音",guitar_fingerpick:"吉他指弹",guitar_strum:"上下扫弦",funk_syncopated:"十六分切分",power_drive:"摇滚推进"},sec.comping_style)}
            </select>
          </div>
          <div class="sec-card-actions">
            <button type="button" class="sec-btn play-sec-btn" title="Audition section">${icon("play")}</button>
            <button type="button" class="sec-btn dup-sec-btn" title="复制并扩展本段落">${icon("copy")}</button>
            <button type="button" class="sec-btn mod-sec-btn" ${sec.locked ? "disabled" : ""} title="切换 +2 半音高潮升调">${keyOffset !== 0 ? "0" : "+2"}</button>
            <button type="button" class="sec-btn lock-btn ${sec.locked ? "is-locked" : ""}" title="${escapeHtml(sec.locked ? t("lockOn") : t("lockOff"))}">${icon(sec.locked ? "lock" : "unlock")}</button>
            <button type="button" class="sec-btn rewish-btn" ${sec.locked ? "disabled" : ""} title="${escapeHtml(t("localRewishBtn"))}">${icon("tune")}</button>
            ${canDeleteSec ? '<button type="button" class="sec-btn del-sec-btn" title="删除本段落">' + icon("trash") + '</button>' : ""}
          </div>
        </div>
        ${contour(sec)}
        <div class="sec-energy-row">
          <span>Energy</span>
          <div class="sec-energy-track"><div class="sec-energy-fill" style="width:${energyPct}%"></div></div>
          <span class="tabular">${energyPct}%</span>
        </div>
        <div class="chord-blocks-row"></div>
        <div class="sec-lyric-preview">${lyricPreview}</div>
      `;

      // Construct chord buttons strictly via DOM dataset & textContent (XSS-safe for historical data)
      const chordsRow = card.querySelector<HTMLElement>(".chord-blocks-row");
      if (chordsRow) {
        (sec.chords || []).forEach((ch, idx) => {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "chord-block";
          btn.dataset.sectionId = String(sec.id ?? "");
          const rawBar = ch?.bar;
          const isValidIntBar = typeof rawBar === "number" && Number.isInteger(rawBar) && rawBar >= 0;
          btn.dataset.bar = rawBar === undefined || rawBar === null ? String(idx) : String(rawBar);
          btn.dataset.chordIdx = String(idx);

          const barSpan = document.createElement("span");
          barSpan.className = "chord-bar-num";
          barSpan.textContent = isValidIntBar
            ? `BAR ${rawBar + 1}`
            : rawBar === undefined || rawBar === null
              ? `BAR ${idx + 1}`
              : `BAR ${String(rawBar)}`;

          const symSpan = document.createElement("span");
          symSpan.className = "chord-symbol";
          symSpan.textContent = String(ch?.symbol ?? "");

          const voicingSpan = document.createElement("span");
          voicingSpan.className = "chord-voicing";
          voicingSpan.textContent = (ch?.midi_voicing || []).map(midiToNoteName).join(" ");

          btn.appendChild(barSpan);
          btn.appendChild(symSpan);
          btn.appendChild(voicingSpan);
          chordsRow.appendChild(btn);
        });
      }

      // Bind section actions
      card.querySelector<HTMLElement>(".play-sec-btn")?.addEventListener("click", () => {
        selectSection(sec.id);
        startPlayback(sec.id);
      });
      card.querySelector<HTMLElement>(".dup-sec-btn")?.addEventListener("click", () => {
        directorCall({ action: "duplicate_section", section_id: sec.id });
      });
      card.querySelector<HTMLElement>(".mod-sec-btn")?.addEventListener("click", () => {
        const nextOffset = Number(sec.key_offset_semitones || 0) !== 0 ? 0 : 2;
        directorCall({ action: "modulate_section", section_id: sec.id, key_offset_semitones: nextOffset });
      });
      card.querySelector<HTMLElement>(".del-sec-btn")?.addEventListener("click", () => {
        directorCall({ action: "remove_section", section_id: sec.id });
      });
      card.querySelector<HTMLElement>(".lock-btn")?.addEventListener("click", () => toggleSectionLock(sec.id));
      card.querySelector<HTMLElement>(".rewish-btn")?.addEventListener("click", () => openRewishModal(sec.id));

      // Instant millisecond-latency chord arpeggio on click
      card.querySelectorAll<HTMLElement>(".chord-block").forEach((btn) => {
        btn.addEventListener("click", () => {
          const cIdx = Number(btn.dataset.chordIdx);
          const chordObj = sec.chords?.[cIdx];
          if (chordObj) {
            synth.previewChord(chordObj.midi_voicing || [60, 64, 67], chordObj.symbol);
            chordColors(sec,cIdx).catch(err=>showToast(err.message,"warn"));
            btn.classList.add("strum-flash");
            global.setTimeout(() => btn.classList.remove("strum-flash"), 280);
          }
        });
      });

      card?.querySelector?.<HTMLElement>(".comping-select")?.addEventListener("change",e=>{
        if(sec.locked) return;
        sec.comping_style=(e.target as HTMLInputElement).value;
        scheduleBlueprintSave({sections:bp.sections});
      });
      grid.appendChild(card);
    }
  }

  // --- TAB 2: Trilingual Prosody & Lyric Studio ---

  return { applyI18nToStaticDom, populatePacksSelect, populatePersonasSelect, populateProjectsSelect, renderTopBarState, renderEngineCapsule, renderVariantCards, renderStylePullSheet, renderHumMotifCard, renderSectionPills, renderStructureTab };
}
