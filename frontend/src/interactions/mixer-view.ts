import type { StudioRuntime } from '../runtime.js';
import type { InteractionPorts } from './ports.js';
import type { WireRecord } from '../types.js';

export function installMixerView(scope: StudioRuntime): Pick<InteractionPorts, "renderMixerDock" | "updateMixTrack" | "renderAll"> {
  const { state, synth, CANONICAL_CORE_TRACKS, MAX_MIXER_TRACKS, global } = scope;
  const {document} = global;
  const {byId} = scope;
  const escapeHtml = (...args: Parameters<StudioRuntime["escapeHtml"]>) => scope.escapeHtml(...args);
  const inferTrackRoleJs = (...args: Parameters<StudioRuntime["inferTrackRoleJs"]>) => scope.inferTrackRoleJs(...args);
  const getAllCatalogInstrumentsFormatted = (...args: Parameters<StudioRuntime["getAllCatalogInstrumentsFormatted"]>) => scope.getAllCatalogInstrumentsFormatted(...args);
  const getTrackInstrumentOptions = (...args: Parameters<StudioRuntime["getTrackInstrumentOptions"]>) => scope.getTrackInstrumentOptions(...args);
  const auditionTrackInstrument = (...args: Parameters<StudioRuntime["auditionTrackInstrument"]>) => scope.auditionTrackInstrument(...args);
  const emitChange = (...args: Parameters<StudioRuntime["emitChange"]>) => scope.emitChange(...args);
  const t = (...args: Parameters<StudioRuntime["t"]>) => scope.t(...args);
  const getBlueprint = (...args: Parameters<StudioRuntime["getBlueprint"]>) => scope.getBlueprint(...args);
  const scheduleBlueprintSave = (...args: Parameters<StudioRuntime["scheduleBlueprintSave"]>) => scope.scheduleBlueprintSave(...args);
  const rerollTrack = (...args: Parameters<StudioRuntime["rerollTrack"]>) => scope.rerollTrack(...args);
  const directorCall = (...args: Parameters<StudioRuntime["directorCall"]>) => scope.directorCall(...args);
  const drawXyPad = (...args: Parameters<StudioRuntime["drawXyPad"]>) => scope.drawXyPad(...args);
  const applyI18nToStaticDom = (...args: Parameters<StudioRuntime["applyI18nToStaticDom"]>) => scope.applyI18nToStaticDom(...args);
  const renderTopBarState = (...args: Parameters<StudioRuntime["renderTopBarState"]>) => scope.renderTopBarState(...args);
  const renderEngineCapsule = (...args: Parameters<StudioRuntime["renderEngineCapsule"]>) => scope.renderEngineCapsule(...args);
  const renderVariantCards = (...args: Parameters<StudioRuntime["renderVariantCards"]>) => scope.renderVariantCards(...args);
  const renderSectionPills = (...args: Parameters<StudioRuntime["renderSectionPills"]>) => scope.renderSectionPills(...args);
  const renderStructureTab = (...args: Parameters<StudioRuntime["renderStructureTab"]>) => scope.renderStructureTab(...args);
  const renderLyricsTab = (...args: Parameters<StudioRuntime["renderLyricsTab"]>) => scope.renderLyricsTab(...args);
  const renderPianoRollTab = (...args: Parameters<StudioRuntime["renderPianoRollTab"]>) => scope.renderPianoRollTab(...args);
  const renderPreviewTab = (...args: Parameters<StudioRuntime["renderPreviewTab"]>) => scope.renderPreviewTab(...args);
  const icon = (...args: Parameters<StudioRuntime["icon"]>) => scope.icon(...args);
  const editFx = (...args: Parameters<StudioRuntime["editFx"]>) => scope.editFx(...args);

  function renderMixerDock() {
    const bp = getBlueprint();
    const wrap = byId("mixer-strips");
    if (!bp || !wrap) return;
    const preset=byId("master-preset");
    if (preset) preset.value=bp.master_preset || "studio_warm";
    const tracks = bp.tracks_mix || [];
    const example = byId("load-example");
    if (example) example.hidden = !state.currentProject?.isSandbox;
    const overview = byId("overview");
    overview?.replaceChildren?.();
    wrap.innerHTML = "";

    for (const tr of tracks) {
      const trackNameRaw = String(tr.name || "track");
      const trackRole = inferTrackRoleJs(trackNameRaw, tr.role);
      const isRemovable = !CANONICAL_CORE_TRACKS.has(trackNameRaw);

      const strip = document.createElement("div");
      strip.className = "mixer-strip";
      strip.dataset.track = tr.name;
      strip.dataset.role = trackRole;

      const trackSlug = trackNameRaw.replace(/[^a-zA-Z0-9_-]/g, "_");
      const trackDisplay = String(tr.label || tr.name || "Track");
      if (overview) {
        const button = document.createElement("button");
        button.textContent = trackDisplay + (tr.mute ? " · 静音" : tr.solo ? " · 独奏" : "");
        button.onclick = () => {
          scope.selectTab("pianoroll");
          const picker = byId("roll-track");
          const layer = Object.hasOwn(scope.layers, tr.name) ? scope.layers[tr.name] : "track:" + tr.name;
          if (Array.from(picker.options).some(option => option.value === layer)) {
            picker.value = layer;
            picker.dispatchEvent(new Event("change"));
          } else document.querySelector(".drum-panel")?.scrollIntoView();
        };
        overview.appendChild(button);
      }
      const gainVal = Number(tr.gain_db ?? 0);
      const gainStr = `${gainVal >= 0 ? "+" : ""}${gainVal.toFixed(1)}dB`;
      const instOptions = getTrackInstrumentOptions(trackNameRaw, tr.instrument || "", trackRole);
      const instOptionsHtml = instOptions
        .map((opt) => `<option value="${escapeHtml(opt.id)}" ${opt.id === tr.instrument ? "selected" : ""}>${escapeHtml(opt.label)}</option>`)
        .join("");

      const knob = (label, input, initial = 0) =>
        ["PAN","LOW","MID","HIGH"].includes(label)
          ? `<label class="bipolar"><span>${label}</span><output></output><i></i>${input}</label>`
          : `
        <label class="knob" data-default="${initial}">
          <svg viewBox="0 0 32 32" aria-hidden="true">
            <circle cx="16" cy="16" r="13" pathLength="100" stroke-dasharray="75 25" transform="rotate(135 16 16)"/>
            <circle class="knob-value" cx="16" cy="16" r="13" pathLength="100" transform="rotate(135 16 16)"/>
            <circle class="knob-body" cx="16" cy="16" r="9.7"/>
            <path class="pointer" d="M16 8v5"/>
          </svg>${input}<span>${label}</span><output></output>
        </label>`;
      strip.innerHTML = `
        <div class="strip-head">
          <div class="strip-name-block">
            <div class="strip-title-row">
              <div class="strip-title" title="${escapeHtml(trackDisplay)}"><b>${String(tracks.indexOf(tr)+1).padStart(2,"0")}</b>${escapeHtml(trackDisplay.split(/[(（]/)[0])}</div>
              ${isRemovable ? `<button type="button" class="ms-btn remove-track-btn" data-action="remove-track" aria-label="${escapeHtml(`Remove ${trackDisplay}`)}" title="移除该扩展轨道">${icon("trash")}</button>` : ""}
            </div>
            <select class="strip-inst-select" id="mix-${escapeHtml(trackSlug)}-instrument" data-action="instrument" aria-label="${escapeHtml(`${trackDisplay} ${t("instSwitchLabel")}`)}" title="${escapeHtml(t("instSwitchLabel"))}">
              ${instOptionsHtml}
            </select>
          </div>
          <div class="strip-controls-top">
            <button class="ms-btn" type="button" data-action="fx" aria-label="${escapeHtml(trackDisplay)} FX">FX</button>
            <button type="button" class="ms-btn mute ${tr.mute ? "active" : ""}" data-action="mute" aria-label="${escapeHtml(`${trackDisplay} Mute`)}" aria-pressed="${tr.mute ? "true" : "false"}">M</button>
            <button type="button" class="ms-btn solo ${tr.solo ? "active" : ""}" data-action="solo" aria-label="${escapeHtml(`${trackDisplay} Solo`)}" aria-pressed="${tr.solo ? "true" : "false"}">S</button>
            <button type="button" class="reroll-btn" data-action="reroll" aria-label="${escapeHtml(`${trackDisplay} ${t("rerollTrackBtn")}`)}" title="${escapeHtml(t("rerollTrackBtn"))}">${icon("retry")}</button>
          </div>
        </div>
        <div class="knob-bank">
          ${knob("PAN", `<input type="range" id="mix-${escapeHtml(trackSlug)}-pan" name="mix_${escapeHtml(trackSlug)}_pan" data-param="pan" aria-label="${escapeHtml(`${trackDisplay} PAN`)}" aria-valuetext="${Number(tr.pan ?? 0)}" min="-100" max="100" step="1" value="${Math.round(Number(tr.pan ?? 0)*100)}">`, 0)}
          ${knob("LOW", `<input type="range" id="mix-${escapeHtml(trackSlug)}-eq_low_db" name="mix_${escapeHtml(trackSlug)}_eq_low_db" data-param="eq_low_db" aria-label="${escapeHtml(`${trackDisplay} LOW`)}" aria-valuetext="${Number(tr.eq_low_db ?? 0)}" min="-12" max="12" step="0.1" value="${Number(tr.eq_low_db ?? 0)}">`, 0)}
          ${knob("REV", `<input type="range" id="mix-${escapeHtml(trackSlug)}-reverb_send" name="mix_${escapeHtml(trackSlug)}_reverb_send" data-param="reverb_send" aria-label="${escapeHtml(`${trackDisplay} REV`)}" aria-valuetext="${Number(tr.reverb_send ?? 0.2)}" min="0" max="1" step="0.01" value="${Number(tr.reverb_send ?? 0.2)}">`, 0.2)}
          ${knob("MID", `<input type="range" id="mix-${escapeHtml(trackSlug)}-eq_mid_db" name="mix_${escapeHtml(trackSlug)}_eq_mid_db" data-param="eq_mid_db" aria-label="${escapeHtml(`${trackDisplay} MID`)}" aria-valuetext="${Number(tr.eq_mid_db ?? 0)}" min="-12" max="12" step="0.1" value="${Number(tr.eq_mid_db ?? 0)}">`, 0)}
          ${knob("DUCK", `<input type="range" id="mix-${escapeHtml(trackSlug)}-sidechain_duck" name="mix_${escapeHtml(trackSlug)}_sidechain_duck" data-param="sidechain_duck" aria-label="${escapeHtml(`${trackDisplay} DUCK`)}" aria-valuetext="${Number(tr.sidechain_duck ?? 0)}" min="0" max="0.9" step="0.01" value="${Number(tr.sidechain_duck ?? 0)}">`, 0)}
          ${knob("HIGH", `<input type="range" id="mix-${escapeHtml(trackSlug)}-eq_high_db" name="mix_${escapeHtml(trackSlug)}_eq_high_db" data-param="eq_high_db" aria-label="${escapeHtml(`${trackDisplay} HIGH`)}" aria-valuetext="${Number(tr.eq_high_db ?? 0)}" min="-12" max="12" step="0.1" value="${Number(tr.eq_high_db ?? 0)}">`, 0)}
        </div>
        <div class="gain-rail">
          <input type="range" class="gain-fader" id="mix-${escapeHtml(trackSlug)}-gain_db" name="mix_${escapeHtml(trackSlug)}_gain_db" data-param="gain_db" aria-orientation="vertical" aria-label="${escapeHtml(`${trackDisplay} ${t("volLabel")}`)}" aria-valuetext="${escapeHtml(gainStr)}" min="-24" max="6" step="0.1" value="${gainVal}">
          <div class="gain-ruler" aria-hidden="true"><i>+6</i><i>0</i><i>−6</i><i>−12</i><i>−18</i><i>−24</i></div>
          <div class="led-meter vertical"><i id="vu-${escapeHtml(trackSlug)}"></i></div>
        </div>
        <output class="gain-label" data-val="gain_db">${gainStr}</output>
      `;

      strip?.querySelector?.<HTMLElement>('[data-action="fx"]')?.addEventListener("click",()=>editFx(tr));
      strip.querySelector<HTMLElement>('[data-action="instrument"]')?.addEventListener("change", (ev) => {
        const nextInst = String((ev.target as HTMLInputElement)?.value || tr.instrument || "");
        if (!nextInst || nextInst === tr.instrument) return;
        updateMixTrack(tr.name, { instrument: nextInst });
        auditionTrackInstrument(tr.name, nextInst, trackRole);
      });
      strip.querySelector<HTMLElement>('[data-action="mute"]')?.addEventListener("click", () => {
        updateMixTrack(tr.name, { mute: !tr.mute });
      });
      strip.querySelector<HTMLElement>('[data-action="solo"]')?.addEventListener("click", () => {
        updateMixTrack(tr.name, { solo: !tr.solo });
      });
      strip.querySelector<HTMLElement>('[data-action="reroll"]')?.addEventListener("click", () => {
        rerollTrack(tr.name, null);
      });
      strip.querySelector<HTMLElement>('[data-action="remove-track"]')?.addEventListener("click", () => {
        if (state.currentProject?.isSandbox) {
          bp.tracks_mix = bp.tracks_mix.filter((x) => x.name !== tr.name);
          synth.setBlueprint(bp);
          renderMixerDock();
          renderTopBarState();
        } else {
          directorCall({ action: "remove_track", track_name: tr.name });
        }
      });

      strip.querySelectorAll<HTMLInputElement>("input[data-param]").forEach((inp) => {
        const dial = inp.closest?.<HTMLLabelElement>(".knob");
        const key = inp.dataset.param;
        function paint() {
          const value = Number(inp.value);
          const fraction = (value - Number(inp.min)) / (Number(inp.max) - Number(inp.min));
          const label = key === "pan" ? (value === 0 ? "居中" : (value < 0 ? "左 " : "右 ") + Math.abs(value))
            : key.endsWith("_db") ? (value > 0 ? "+" : "") + value.toFixed(1)+" dB" : Math.round(value*100)+"%";
          inp.setAttribute("aria-valuetext",label);
          const rail = inp.closest?.<HTMLElement>(".bipolar");
          rail?.style.setProperty("--start", Math.min(50, fraction*100)+"%");
          rail?.style.setProperty("--fill", Math.abs(fraction*100-50)+"%");
          const out = rail ? rail.querySelector("output") : dial ? dial.querySelector("output") : strip.querySelector<HTMLElement>('[data-val="gain_db"]');
          if (out) out.textContent = label;
          dial?.style?.setProperty?.("--angle", (-135+270*fraction)+"deg");
          dial?.querySelector<SVGCircleElement>(".knob-value")?.setAttribute("stroke-dasharray", `${75*fraction} 100`);
        }
        function move(value, commit) {
          inp.value = String(value);
          inp.dispatchEvent(new Event("input",{bubbles:true}));
          if (commit) inp.dispatchEvent(new Event("change",{bubbles:true}));
        }
        const bipolar = inp.closest?.<HTMLElement>(".bipolar");
        if (bipolar) {
          const output = bipolar.querySelector("output");
          const number = document.createElement("input");
          number.type = "number";
          number.min = inp.min;
          number.max = inp.max;
          number.step = inp.step;
          number.hidden = true;
          number.setAttribute("aria-label", inp.getAttribute("aria-label") + " 数值");
          bipolar.after(number);
          output.tabIndex = 0;
          output.title = "输入数值";
          output.setAttribute("role", "button");
          function edit() {
            number.value = inp.value;
            number.hidden = false;
            number.focus();
            number.select();
          }
          output.onclick = e => { e.preventDefault(); edit(); };
          output.onkeydown = e => {
            if (["Enter"," "].includes(e.key)) { e.preventDefault(); edit(); }
          };
          number.onkeydown = e => {
            if (e.key === "Escape") { number.value = inp.value; number.blur(); }
            if (e.key === "Enter" && number.reportValidity()) number.blur();
          };
          number.onblur = () => {
            number.hidden = true;
            if (number.value && number.validity.valid && number.valueAsNumber !== Number(inp.value))
              move(number.valueAsNumber, true);
          };
        }
        paint();
        inp.addEventListener("input", () => {
          tr[key] = Number(inp.value) / (key === "pan" ? 100 : 1);
          synth.applyTracksMix(bp.tracks_mix);
          paint();
        });
        inp.addEventListener("dblclick", e => { e.preventDefault(); move(Number(dial?.dataset.default || 0),true); });
        if (dial) {
          let start = null;
          inp.addEventListener("pointerdown",e => {
            if (e.button !== 0) return;
            e.preventDefault();
            inp.focus({preventScroll:true});
            start = {y:e.clientY, v:Number(inp.value)};
            inp.setPointerCapture(e.pointerId);
          });
          inp.addEventListener("pointermove",e => {
            if (!start) return;
            move(start.v+(start.y-e.clientY)*(Number(inp.max)-Number(inp.min))/(e.shiftKey?800:120),false);
          });
          inp.addEventListener("lostpointercapture",() => {
            if (start && start.v !== Number(inp.value)) inp.dispatchEvent(new Event("change",{bubbles:true}));
            start = null;
          });
          inp.addEventListener("wheel",e => {
            e.preventDefault();
            move(Number(inp.value)-Math.sign(e.deltaY)*Number(inp.step),true);
          },{passive:false});
        }
        inp.addEventListener("change", () => {
          scheduleBlueprintSave({ tracks_mix: bp.tracks_mix });
          emitChange("mixer");
        });
      });

      wrap.appendChild(strip);
    }

    if (tracks.length < MAX_MIXER_TRACKS) {
      const addCard = document.createElement("div");
      addCard.className = "add-track-strip";
      const allOpts = getAllCatalogInstrumentsFormatted()
        .map((opt) => `<option value="${escapeHtml(opt.id)}">${escapeHtml(opt.label)}</option>`)
        .join("");
      addCard.innerHTML = `
        <div class="add-track-title">${escapeHtml(t("addTrackBtn"))} (${tracks.length}/${MAX_MIXER_TRACKS})</div>
        <select id="add-track-inst-select" class="strip-inst-select" aria-label="Select instrument for new track">
          ${allOpts}
        </select>
        <button type="button" id="btn-add-track" class="btn-aurora btn-xs" style="width:100%">
          ${escapeHtml(t("addTrackBtn"))}
        </button>
      `;
      addCard.querySelector<HTMLElement>("#btn-add-track")?.addEventListener("click", () => {
        const inst = addCard.querySelector<HTMLSelectElement>("#add-track-inst-select")?.value || "violin_solo";
        directorCall({ action: "add_track", instrument: inst });
      });
      wrap.appendChild(addCard);
    }
  }

  function updateMixTrack(trackName: string, patch: WireRecord) {
    const bp = getBlueprint();
    if (!bp || !Array.isArray(bp.tracks_mix)) return;
    const tr = bp.tracks_mix.find((x) => x.name === trackName);
    if (!tr) return;
    Object.assign(tr, patch);
    synth.applyTracksMix(bp.tracks_mix);
    renderMixerDock();
    scheduleBlueprintSave({ tracks_mix: bp.tracks_mix });
    emitChange("mixer");
  }

  function renderQaPanel() {
    const qa = state.currentProject?.qa_report || {};
    const statusPill = byId("qa-status-pill");
    const scoreEl = byId("qa-overall-score");
    const summaryEl = byId("qa-summary-line");
    const hasQa = Boolean(qa && qa.gates && Object.keys(qa.gates).length > 0);

    if (statusPill) {
      statusPill.className = `qa-badge-pill ${!hasQa ? "unrendered" : qa.passed ? "pass" : "fail"}`;
      statusPill.textContent = !hasQa ? "GATE QA" : qa.passed ? "QA PASS" : "QA CHECK";
    }
    if (scoreEl) {
      scoreEl.textContent = hasQa ? `${Number(qa.overall_score).toFixed(1)}` : "—";
    }

    const g1 = qa.gates?.G1_true_peak;
    const g2 = qa.gates?.G2_loudness_dynamics;
    const g3 = qa.gates?.G3_harmonic_alignment;
    const g4 = state.liveG4 ?? qa.gates?.G4_prosody_and_cliche;

    const map = [
      ["G1_true_peak", "gate-val-g1", g1 ? `${g1.true_peak_dbtp}dB` : "—"],
      ["G2_loudness_dynamics", "gate-val-g2", g2 ? `${g2.integrated_lufs}LU` : "—"],
      ["G3_harmonic_alignment", "gate-val-g3", g3 ? `${Math.round((g3.in_harmony_ratio ?? 1) * 100)}%` : "—"],
      ["G4_prosody_and_cliche", "gate-val-g4", g4 ? `${g4.score}` : "—"],
      ["G5_acoustic_clarity","gate-val-g5",qa.gates?.G5_acoustic_clarity?.score ?? "—"],
    ];

    for (const [gKey, valId, text] of map) {
      const chip = document.querySelector?.<HTMLElement>(`.gate-chip[data-gate="${gKey}"]`);
      const valEl = byId(valId);
      const gObj = gKey==="G4_prosody_and_cliche" ? g4 : qa.gates?.[gKey];
      if (valEl) valEl.textContent = text;
      if (chip) {
        chip.classList.toggle("pass", Boolean(gObj && gObj.passed));
        chip.classList.toggle("fail", Boolean(gObj && gObj.passed === false));
        chip.title = gObj?.summary || "";
      }
    }

    if (summaryEl) {
      if (!hasQa) {
        summaryEl.textContent = t("qaIdleHint");
      } else if (qa.warnings && qa.warnings.length) {
        summaryEl.textContent = qa.warnings.join(" | ");
      } else {
        summaryEl.textContent = `G1–G5 All Passed · Hash ${qa.blueprint_hash || ""} · ${g2?.integrated_lufs ?? ""} LUFS`;
      }
    }
  }

  function renderAll() {
    applyI18nToStaticDom();
    renderTopBarState();
    renderEngineCapsule();
    renderVariantCards();
    renderSectionPills();
    renderStructureTab();
    renderLyricsTab();
    renderPianoRollTab();
    renderPreviewTab();
    renderMixerDock();
    renderQaPanel();
    drawXyPad();
  }

  return { renderMixerDock, updateMixTrack, renderAll };
}
