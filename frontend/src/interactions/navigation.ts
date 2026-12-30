import { bindGuide } from './guide.js';
import type { StudioRuntime } from '../runtime.js';
import type { InteractionPorts } from './ports.js';
import type { StudioElement, StudioElementLookup } from './dom.js';

export function installNavigation(scope: StudioRuntime): Pick<InteractionPorts, "selectTab" | "selectSection" | "setUiLang" | "byId" | "iconMarkup" | "icon" | "preference" | "narrow" | "setupPanels"> {
  const { global, state, I18N } = scope;
  const {document} = global;
  const emitChange = (...args: Parameters<StudioRuntime["emitChange"]>) => scope.emitChange(...args);
  const reportUiFocus = (...args: Parameters<StudioRuntime["reportUiFocus"]>) => scope.reportUiFocus(...args);
  const toggleWishDock = (...args: Parameters<StudioRuntime["toggleWishDock"]>) => scope.toggleWishDock(...args);
  const drawXyPad = (...args: Parameters<StudioRuntime["drawXyPad"]>) => scope.drawXyPad(...args);
  const drawPianoRoll = (...args: Parameters<StudioRuntime["drawPianoRoll"]>) => scope.drawPianoRoll(...args);
  const populatePacksSelect = (...args: Parameters<StudioRuntime["populatePacksSelect"]>) => scope.populatePacksSelect(...args);
  const populatePersonasSelect = (...args: Parameters<StudioRuntime["populatePersonasSelect"]>) => scope.populatePersonasSelect(...args);
  const renderSectionPills = (...args: Parameters<StudioRuntime["renderSectionPills"]>) => scope.renderSectionPills(...args);
  const renderLyricsTab = (...args: Parameters<StudioRuntime["renderLyricsTab"]>) => scope.renderLyricsTab(...args);
  const renderPianoRollTab = (...args: Parameters<StudioRuntime["renderPianoRollTab"]>) => scope.renderPianoRollTab(...args);
  const renderPreviewTab = (...args: Parameters<StudioRuntime["renderPreviewTab"]>) => scope.renderPreviewTab(...args);
  const renderAll = (...args: Parameters<StudioRuntime["renderAll"]>) => scope.renderAll(...args);

  // ====================================================================
  // 11. Navigation & Event Wiring
  // ====================================================================

  function selectTab(tabName: string) {
    if (tabName === "wish" && global.innerWidth >= 720) { toggleWishDock(false); return; }
    if (!["wish", "mix", "structure", "lyrics", "pianoroll", "preview"].includes(tabName)) return;
    const picker = document.querySelector?.<HTMLSelectElement>("#view-picker");
    if (picker) picker.value = tabName;
    state.activeTab = tabName as StudioRuntime["state"]["activeTab"];
    document.querySelectorAll<HTMLElement>(".tab-btn").forEach((btn) => {
      const active = btn.dataset.tab === tabName;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });
    document.querySelectorAll<HTMLElement>(".tab-panel").forEach((panel) => {
      panel.classList.toggle("active", panel.dataset.panel === tabName);
    });
    if (tabName === "pianoroll") {
      global.requestAnimationFrame(() => renderPianoRollTab());
    } else if (tabName === "preview") {
      renderPreviewTab();
    } else if (tabName === "lyrics") {
      renderLyricsTab();
    }
    reportUiFocus();
    emitChange("tab");
  }

  function selectSection(sectionId: string) {
    state.activeSectionId = sectionId;
    renderSectionPills();
    renderLyricsTab();
    renderPianoRollTab();
    reportUiFocus();
    emitChange("section");
  }

  function setUiLang(lang: string) {
    if (!I18N[lang]) return;
    state.uiLang = lang as StudioRuntime["state"]["uiLang"];
    document.documentElement.lang = lang === "zh" ? "zh-CN" : lang;
    populatePacksSelect();
    populatePersonasSelect();
    renderAll();
    emitChange("uiLang");
  }

  const byId: StudioElementLookup = <Id extends string>(id: Id) =>
    (document.getElementById?.(id) ?? null) as StudioElement<Id> | null;
  const paths = {
    structure: "M3 4h12v4H3zM9 10h12v4H9zM3 16h10v4H3z",
    text: "M4 5h16M4 10h12M4 15h16M4 20h9",
    keys: "M2 5h20v14H2zM7 5v8h2V5m6 0v8h2V5M8 13v6m8-6v6",
    disc: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M14 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0M6 11q0-4 5-5",
    pen: "m4 16 13-13 4 4L8 20l-5 1zM14 6l4 4",
    copy: "M8 8h13v13H8zM4 16H3V3h13v1",
    search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6",
    undo: "M9 4 3 10l6 6M3 10h11q7 0 7 9",
    redo: "m15 4 6 6-6 6m6-6H10q-7 0-7 9",
    mic: "M9 5a3 3 0 1 1 6 0v6a3 3 0 1 1-6 0ZM5 10a7 7 0 0 0 14 0M12 17v4M9 21h6",
    sliders: "M5 3v7m0 4v7M12 3v12m0 4v2M19 3v2m0 4v12M2 10h6v4H2zM9 15h6v4H9zM16 5h6v4h-6z",
    sun: "M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l2 2m10 10 2 2M5 19l2-2M17 7l2-2",
    moon: "M20 15A9 9 0 0 1 9 3a9.5 9.5 0 1 0 11 12Z",
    link: "m9 15 6-6m-8 2-2 2a4 4 0 0 0 6 6l2-2m-2-10 2-2a4 4 0 0 1 6 6l-2 2",
    wave: "M3 10v4m4-8v12m5-15v18m5-14v10m4-7v4",
    play: "M6 4v16l14-8Z", close: "M5 5l14 14M19 5 5 19",
    lock: "M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3m-4 5v2",
    unlock: "M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0m-4 8v2",
    speaker: "M3 9h4l5-5v16l-5-5H3zM16 8q4 4 0 8m3-11q6 7 0 14",
    mute: "M3 9h4l5-5v16l-5-5H3zM16 9l6 6m0-6-6 6",
    retry: "M20 10a8 8 0 1 0 0 5M20 4v6h-6",
    trash: "M3 6h18M6 6l1 15h10l1-15M9 6V3h6v3m-5 4v7m4-7v7",
    tune: "M4 7h16M4 17h16M8 4v6m8 4v6",
  };
  const iconMarkup = (name: string) => icon(name);
  function icon(name: string) {
    return `<svg class="glyph" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5"><path d="${paths[name]}"/></svg>`;
  }
  function preference(key: string, value?: string) {
    try {
      if (value !== undefined) global.localStorage?.setItem("musewish." + key, value);
      return global.localStorage?.getItem("musewish." + key);
    } catch { return null; }
  }
  function setTheme(value) {
    const light = value === "silver";
    document.documentElement?.setAttribute?.("data-theme", light ? "silver" : "obsidian");
    const button = byId("btn-theme");
    if (button) button.innerHTML = icon(light ? "moon" : "sun");
    preference("theme", light ? "silver" : "obsidian");
    if(state.activeTab==="pianoroll")drawPianoRoll();
  }
  function narrow() { return global.innerWidth >= 720 && global.innerWidth <= 1120; }
  function setupPanels() {
    document.querySelectorAll<HTMLElement>("[data-icon]").forEach(el => { el.innerHTML = icon(el.dataset.icon); });
    setTheme(preference("theme"));
    byId("btn-theme")?.addEventListener("click", () => setTheme(document.documentElement?.dataset.theme === "silver" ? "obsidian" : "silver"));
    const tabs = document.querySelectorAll<HTMLElement>("[data-dock]");
    function choose(key) {
      tabs.forEach(el => el.setAttribute("aria-pressed", String(el.dataset.dock === key)));
      document.querySelectorAll<HTMLElement>(".dock-card").forEach(el => {
        const group = el.classList.contains("hum-card") ? "hum" :
          el.classList.contains("style-card") || el.classList.contains("xy-card") ? "style" : "wish";
        el.hidden = group !== key;
      });
      if (key === "style") drawXyPad();
    }
    tabs.forEach(el => el.addEventListener("click", () => choose(el.dataset.dock)));
    choose("wish");
    const picker = document.querySelector?.<HTMLSelectElement>("#view-picker");
    if (picker) {
      const buttons = [...document.querySelectorAll<HTMLButtonElement>(".tab-btn")];
      for (const button of buttons) {
        picker.add(new Option(button.dataset.tab === "preview" ? "预览" : button.textContent, button.dataset.tab));
        button.addEventListener("keydown", e => {
          if (!["ArrowLeft","ArrowRight"].includes(e.key)) return;
          const visible = buttons.filter(b => b.offsetWidth && b.closest("nav"));
          if (!visible.includes(button)) return;
          const next = visible[(visible.indexOf(button) + (e.key === "ArrowLeft" ? -1 : 1) + visible.length) % visible.length];
          next.focus();
          next.click();
        });
      }
      picker.value = state.activeTab;
      picker.onchange = () => selectTab(picker.value);
      bindGuide(document);
      const more = byId("more");
      more.onclick = e => {
        if ((e.target as Element).closest("button:not(#btn-search)")) more.hidePopover();
      };
      byId("load-example").onclick = () => {
        if (state.currentProject?.isSandbox) scope.startPlayback();
      };
      if (typeof ResizeObserver !== "undefined") {
        new ResizeObserver(() => {
          fit();
          if (state.activeTab === "pianoroll") drawPianoRoll();
        }).observe(byId("daw-shell"));
      }
    }
    let mode;
    function fit() {
      const current = narrow() ? "narrow" : global.innerWidth < 720 ? "phone" : "wide";
      if (current !== "phone" && state.activeTab === "wish") {
        selectTab("structure");
        toggleWishDock(false);
      } else if (!mode) toggleWishDock(false);
      mode = current;
    }
    fit();
    global.addEventListener("resize", fit);
    byId("drawer-shade")?.addEventListener("click", () => toggleWishDock(true));
    for (const side of ["dock", "mixer"]) {
      const bar = byId(side + "-splitter");
      const shell = byId("daw-shell");
      const pane = document.querySelector?.<HTMLElement>(side === "dock" ? ".left-dock" : ".qa-master-panel");
      if (!bar || !pane || !shell) continue;
      const isX = side === "dock";
      const variable = isX ? "--dock-width" : "--mix-height";
      const size = () => isX ? pane.offsetWidth : pane.offsetHeight;
      const coord = e => isX ? e.clientX : -e.clientY;
      let origin = null;
      function change(value) {
        const min = isX ? 280 : 160;
        const max = isX ? Math.min(510, global.innerWidth * .41) : Math.min(550, pane.parentElement.clientHeight * .65);
        const next = Math.round(Math.min(max, Math.max(min, value)));
        shell.style?.setProperty?.(variable, isX ? (100 * next / shell.clientWidth) + "%" : next + "px");
        bar.setAttribute("aria-valuenow", String(next));
        if (state.activeTab === "pianoroll") drawPianoRoll();
        if (isX) drawXyPad();
      }
      bar.addEventListener("pointerdown", e => {
        origin = size() - coord(e);
        bar.setPointerCapture(e.pointerId);
      });
      bar.addEventListener("pointermove", e => { if (origin !== null) change(origin + coord(e)); });
      bar.addEventListener("lostpointercapture", () => { origin = null; });
      bar.addEventListener("dblclick", () => { shell.style.removeProperty(variable); change(size()); });
      bar.addEventListener("keydown", e => {
        if (!/^Arrow/.test(e.key)) return;
        e.preventDefault();
        change(size() + (/Up|Right/.test(e.key) ? 12 : -12));
      });
    }
  }

  return { selectTab, selectSection, setUiLang, byId, iconMarkup, icon, preference, narrow, setupPanels };
}
