import type { StudioRuntime } from '../runtime.js';
import type { InteractionPorts } from './ports.js';
import type { WireRecord } from '../types.js';

export function installEditorView(scope: StudioRuntime): Pick<InteractionPorts, "renderLyricsTab" | "renderPianoRollTab" | "renderDrumMatrix" | "engrave" | "renderPreviewTab" | "syncVinylActiveLine"> {
  const { global, state, synth, layers } = scope;
  const {document} = global;
  const {byId} = scope;
  const midiToNoteName = (...args: Parameters<StudioRuntime["midiToNoteName"]>) => scope.midiToNoteName(...args);
  const escapeHtml = (...args: Parameters<StudioRuntime["escapeHtml"]>) => scope.escapeHtml(...args);
  const toneBadgeText = (...args: Parameters<StudioRuntime["toneBadgeText"]>) => scope.toneBadgeText(...args);
  const inferTrackRoleJs = (...args: Parameters<StudioRuntime["inferTrackRoleJs"]>) => scope.inferTrackRoleJs(...args);
  const t = (...args: Parameters<StudioRuntime["t"]>) => scope.t(...args);
  const getBlueprint = (...args: Parameters<StudioRuntime["getBlueprint"]>) => scope.getBlueprint(...args);
  const getActiveSection = (...args: Parameters<StudioRuntime["getActiveSection"]>) => scope.getActiveSection(...args);
  const showToast = (...args: Parameters<StudioRuntime["showToast"]>) => scope.showToast(...args);
  const apiRequest = (...args: Parameters<StudioRuntime["apiRequest"]>) => scope.apiRequest(...args);
  const scheduleBlueprintSave = (...args: Parameters<StudioRuntime["scheduleBlueprintSave"]>) => scope.scheduleBlueprintSave(...args);
  const rollTrackName = (...args: Parameters<StudioRuntime["rollTrackName"]>) => scope.rollTrackName(...args);
  const drawPianoRoll = (...args: Parameters<StudioRuntime["drawPianoRoll"]>) => scope.drawPianoRoll(...args);
  const openRewishModal = (...args: Parameters<StudioRuntime["openRewishModal"]>) => scope.openRewishModal(...args);
  const barLength = (...args: Parameters<StudioRuntime["barLength"]>) => scope.barLength(...args);
  const accentSteps = (...args: Parameters<StudioRuntime["accentSteps"]>) => scope.accentSteps(...args);
  const editToken = (...args: Parameters<StudioRuntime["editToken"]>) => scope.editToken(...args);

  function renderLyricsTab() {
    const sec = getActiveSection();
    const ribbon = byId("prosody-tokens-ribbon");
    const linesWrap = byId("lyrics-lines-list");
    const scoreEl = byId("prosody-score-readout");
    const lintBadge = byId("lyric-lint-badge");
    const lintIssuesBox = byId("lyric-lint-issues");
    if (!sec || !ribbon || !linesWrap) return;

    // Linter Badge
    const lint = state.lyricLint || { passed: true, score: 100, p0_count: 0, issues: [] };
    if (lintBadge) {
      lintBadge.textContent = `De-AI Lint: ${lint.score ?? 100} (P0=${lint.p0_count ?? 0})`;
      lintBadge.classList.toggle("warn", lint.passed === false || (lint.p0_count || 0) > 0);
    }
    if (lintIssuesBox) {
      if (Array.isArray(lint.issues) && lint.issues.length > 0) {
        lintIssuesBox.hidden = false;
        lintIssuesBox.innerHTML = lint.issues
          .map(
            (iss) =>
              `<div><strong>[${escapeHtml(iss.severity)}]</strong> "${escapeHtml(iss.matched)}" → ${escapeHtml(iss.suggestion)}</div>`
          )
          .join("");
      } else {
        lintIssuesBox.hidden = true;
      }
    }

    // Tokens Ribbon
    const tokens = sec.lyric_tokens || [];
    const okCount = tokens.filter((tk) => tk.prosody_ok !== false).length;
    const pScore = tokens.length ? ((okCount / tokens.length) * 100).toFixed(1) : "100.0";
    if (scoreEl) {
      scoreEl.textContent = `Prosody: ${pScore}/100 (${okCount}/${tokens.length})`;
    }

    if (!tokens.length) {
      ribbon.innerHTML = `<div class="toolbar-tip" style="padding:14px">${escapeHtml(t("emptyLyricsHint"))}</div>`;
    } else {
      ribbon.innerHTML = "";
      tokens.forEach((tok) => {
        const chip = document.createElement("button");
        chip.type = "button";
        const isConflict = tok.prosody_ok === false;
        chip.className = `prosody-token lang-${tok.lang || "zh"} ${isConflict ? "conflict" : ""}`;
        chip.title = tok.issue_hint || `${tok.text} (${tok.phonetic || tok.lang}) · ${midiToNoteName(tok.midi_pitch)}`;
        chip.innerHTML = `
          <span class="tok-text">${escapeHtml(tok.text)}</span>
          <span class="tok-phonetic">${escapeHtml(tok.phonetic_override || tok.phonetic || tok.lang)}</span>
          <span class="tok-meta-row">
            <span class="tok-tone-pill">${escapeHtml(toneBadgeText(tok))}</span>
            <span class="tok-pitch">${escapeHtml(midiToNoteName(tok.midi_pitch))}</span>
          </span>
          ${isConflict && tok.issue_hint ? `<span class="tok-hint">${escapeHtml(tok.issue_hint.slice(0, 42))}</span>` : ""}
        `;
        chip?.addEventListener("click", () => {
          if (!sec.locked) editToken(tok);
          synth.previewNote(Number(tok.midi_pitch || 64), "vocal");
        });
        ribbon.appendChild(chip);
      });
    }

    // Editable Lyric Lines + Single-Line Rewrite
    const lines = sec.lyrics_lines && sec.lyrics_lines.length ? sec.lyrics_lines : [""];
    linesWrap.innerHTML = "";
    lines.forEach((line, idx) => {
      const row = document.createElement("div");
      row.className = "lyric-line-row";
      row.innerHTML = `
        <span class="lyric-line-idx">${String(idx + 1).padStart(2, "0")}</span>
        <input type="text" class="lyric-line-input" data-line-idx="${idx}" value="${escapeHtml(line)}" ${sec.locked ? "disabled" : ""}>
        <button type="button" class="btn-subtle btn-xs" data-rhyme-end ${sec.locked?"disabled":""}>韵 · ${escapeHtml(line.match(/[a-z']+|[一-龥ぁ-ヿ]/gi)?.at(-1)||"—")}</button>
        <button type="button" class="btn-subtle btn-xs rewrite-line-btn" data-line-idx="${idx}" ${sec.locked ? "disabled" : ""}>${escapeHtml(t("rewriteLineBtn"))}</button>
      `;
      row?.querySelector?.<HTMLElement>("[data-rhyme-end]")?.addEventListener?.("click",()=>{
        const end=(idx+1)*sec.bars*barLength()/lines.length;
        const tok=tokens.filter(t=>t.beat_start<end).at(-1);
        if(tok&&!sec.locked)editToken(tok);
      });
      row.querySelector<HTMLElement>(".rewrite-line-btn")?.addEventListener("click", () => {
        openRewishModal(sec.id, `精修重写第 ${idx + 1} 句歌词，保留具象生活物件意象并贴合当前旋律重音`);
      });
      linesWrap.appendChild(row);
    });
  }

  // --- TAB 3: Piano Roll + MusePattern DSL + 16-Step Drum Matrix ---
  function renderPianoRollTab() {
    global.MusePerformance?.sync?.();
    const sec = getActiveSection();
    if (!sec) return;
    const picker = byId("roll-track");
    if (picker) {
      const tracks = (getBlueprint()?.tracks_mix || []).filter(tr => !["drums","perc"].includes(inferTrackRoleJs(tr.name,tr.role)));
      picker.innerHTML = tracks.map(tr => {
        const layer = Object.hasOwn(layers,tr.name) ? layers[tr.name] : "track:"+tr.name;
        return `<option value="${escapeHtml(layer)}">${escapeHtml(tr.label || tr.name)}</option>`;
      }).join("");
      if (!tracks.some(tr => tr.name === rollTrackName())) state.rollLayer = picker.value || "melody_notes";
      picker.value = state.rollLayer;
    }
    const dslEl = byId("musepattern-input");
    if (dslEl && document.activeElement !== dslEl) {
      dslEl.value = state.rollLayer === "melody_notes" ? sec.pattern_dsl || "" : (sec.track_patterns?.[rollTrackName()] || "");
    }
    document.querySelectorAll<HTMLElement>(".layer-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.layer === state.rollLayer);
    });
    if (typeof global.EventSource === "function" && state.activeTab === "pianoroll" &&
        state.rollLayer !== "melody_notes" && dslEl && !state.currentProject?.isSandbox && !state.transport.playing) {
      const track = rollTrackName();
      const pid = state.currentProject?.project_id;
      const prior = dslEl.value;
      apiRequest(`/api/projects/${encodeURIComponent(pid)}/pattern-sync`,{
        method:"POST",body:{preview:true,track_name:track,section_id:sec.id,direction:"notes_to_dsl"}
      }).then(data => {
        if (getActiveSection() === sec && track === rollTrackName() && dslEl.value === prior && document.activeElement !== dslEl)
          dslEl.value = data.pattern_dsl || "";
      }).catch(err => showToast(err.message,"warn"));
    }
    renderDrumMatrix(sec);
    drawPianoRoll();
  }

  function renderDrumMatrix(sec: WireRecord | null) {
    const container = byId("drum-matrix");
    if (!container || !sec) return;
    const key = byId("drum-mode")?.value === "drum_fill_grid" ? "drum_fill_grid" : "drum_grid";
    const grid = sec[key] || {};
    const count = barLength()*4;
    const enable = byId("fill-enabled");
    if (enable) { enable.checked = Boolean(sec.has_drum_fill); enable.disabled = Boolean(sec.locked); }
    container.style?.setProperty?.("--steps", String(count));
    const heading = document.querySelector?.<HTMLElement>('[data-i18n="drumMatrixTitle"]');
    if (heading) heading.textContent = t("drumMatrixTitle").replace("16",String(count));
    const lanes = ["kick", "snare", "chh", "ohh", "clap", "tom", "rim", "crash"];
    container.innerHTML = "";

    for (const lane of lanes) {
      const steps = Array.from({length:count},(_,i) => grid[lane]?.[i] || 0);

      const row = document.createElement("div");
      row.className = "drum-row";
      row.dataset.lane = lane;

      const labelBtn = document.createElement("button");
      labelBtn.type = "button";
      labelBtn.className = "drum-lane-btn";
      labelBtn.textContent = lane;
      labelBtn.addEventListener("click", () => synth.previewDrum(lane));
      row.appendChild(labelBtn);

      for (let s = 0; s < count; s += 1) {
        const pad = document.createElement("button");
        pad.type = "button";
        pad.className = `drum-pad ${s % accentSteps() === 0 ? "beat-head" : ""} ${steps[s] ? "active" : ""} ${
          state.transport.playingSectionId === sec.id && state.transport.stepInBar === s ? "step-cursor" : ""
        }`;
        pad.dataset.lane = lane;
        pad.dataset.step = String(s);
        pad.setAttribute("aria-label", `${lane} step ${s + 1}`);
        pad.addEventListener("click", () => {
          if (sec.locked) {
            showToast("Section is locked — unlock to edit drums.", "warn", 1800);
            return;
          }
          steps[s] = steps[s] ? 0 : 1;
          grid[lane] = steps;
          sec[key] = grid;
          if (key === "drum_fill_grid") {
            sec.has_drum_fill = true;
            if (enable) enable.checked = true;
          }
          pad.classList.toggle("active", Boolean(steps[s]));
          if (steps[s]) {
            synth.previewDrum(lane);
          }
          synth.setBlueprint(getBlueprint());
          scheduleBlueprintSave({ sections: getBlueprint().sections });
        });
        row.appendChild(pad);
      }
      container.appendChild(row);
    }
  }

  // --- TAB 4: Printable A4 Lead Sheet & Rotating Vinyl Lyric Card ---
  let sheetSeq=0;
  async function engrave(printNow=false) {
    const paper=byId("live-leadsheet-paper"), bp=getBlueprint();
    if(!paper || !bp) return;
    const seq=++sheetSeq;
    try {
      const result=await apiRequest("/api/lead-sheet/"+(byId("sheet-mode")?.value||"dual"),{method:"POST",body:bp});
      if(seq!==sheetSeq || bp!==getBlueprint()) return;
      paper.innerHTML=result.svg;
      if(printNow) global.print?.();
    } catch(e) { if(seq===sheetSeq) paper.textContent=e.message; }
  }

  function renderPreviewTab() {
    const bp = getBlueprint();
    if (!bp) return;

    if(state.activeTab==="preview") void engrave();

    // 2. Rotating Vinyl Lyric Card
    const vTitle = byId("vinyl-label-title");
    const vMeta = byId("vinyl-label-meta");
    const vLyrics = byId("vinyl-lyrics-window");
    const tagsEl = byId("preview-prompt-tags");

    if (vTitle) vTitle.textContent = bp.title.slice(0, 12);
    if (vMeta) vMeta.textContent = `${bp.bpm} · ${bp.key_root}`;
    if (tagsEl) tagsEl.textContent = bp.prompt_tags_export || "—";

    if (vLyrics) {
      const lyricItems = [];
      for (const sec of bp.sections || []) {
        (sec.lyrics_lines || []).forEach((ln, idx) => {
          lyricItems.push({ secId: sec.id, kind: sec.kind, lineIdx: idx, text: ln });
        });
      }
      if (!lyricItems.length) {
        vLyrics.innerHTML = `<div class="vinyl-lyric-line active-line">Instrumental Obsidian Aurora Session </div>`;
      } else {
        vLyrics.innerHTML = lyricItems
          .map(
            (it, idx) =>
              `<div class="vinyl-lyric-line ${idx === 0 ? "active-line" : ""}" data-sec-id="${escapeHtml(it.secId)}" data-line-idx="${it.lineIdx}">[${escapeHtml(it.kind)}] ${escapeHtml(it.text)}</div>`
          )
          .join("");
      }
    }
  }

  function syncVinylActiveLine(sectionId: string, sectionBeat: number) {
    const win = byId("vinyl-lyrics-window");
    if (!win) return;
    const rows = Array.from(win.querySelectorAll<HTMLElement>(".vinyl-lyric-line"));
    if (!rows.length) return;
    const secRows = rows.filter((r) => r.dataset.secId === sectionId);
    if (!secRows.length) return;
    const sec = getBlueprint()?.sections?.find((s) => s.id === sectionId);
    const totalBeats = Math.max(barLength(), Number(sec?.bars || 4) * barLength());
    const lineIdx = Math.min(secRows.length - 1, Math.floor((sectionBeat / totalBeats) * secRows.length));
    rows.forEach((r) => r.classList.remove("active-line"));
    secRows[lineIdx]?.classList.add("active-line");
  }

  // --- BOTTOM DOCK: multitrack mixer and master bus ---

  return { renderLyricsTab, renderPianoRollTab, renderDrumMatrix, engrave, renderPreviewTab, syncVinylActiveLine };
}
