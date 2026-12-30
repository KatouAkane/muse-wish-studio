import { applyDocumentTheme, applyHostStyleVariables } from '@modelcontextprotocol/ext-apps';
import {
  app,
  applySnapshot,
  attachRenderer,
  handleRefresh,
  handleTogglePlay,
  state,
  syncLayoutMode,
} from './app/controller.js';
import type { SidebarSnapshot } from './app/contracts.js';
import { render } from './app/render.js';

attachRenderer(render);
let sawToolResult = false;

// Global keyboard shortcut: Space toggles Play/Pause outside form controls
window.addEventListener('keydown', (e) => {
  if (e.code !== 'Space' || e.altKey || e.ctrlKey || e.metaKey) return;
  const target = e.target as HTMLElement | null;
  const tag = target?.tagName?.toUpperCase() || '';
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target?.isContentEditable) return;
  if (!state.snapshot?.active_project) return;
  e.preventDefault();
  handleTogglePlay();
});

// Responsive breakpoint watcher (global vs aux_pane <= 520px)
let resizeTimer: number | null = null;
window.addEventListener('resize', () => {
  if (resizeTimer) window.clearTimeout(resizeTimer);
  resizeTimer = window.setTimeout(() => {
    syncLayoutMode();
  }, 60);
});

// MCP App Handshake (register all handlers BEFORE app.connect())
// =========================================================================

app.ontoolinput = () => {
  state.loading = true;
  render();
};

app.ontoolresult = (result) => {
  sawToolResult = true;
  if (result?.structuredContent) {
    applySnapshot(result.structuredContent as unknown as SidebarSnapshot);
  } else {
    state.loading = false;
    render();
  }
};

app.ontoolcancelled = () => {
  state.loading = false;
  state.busyAction = '';
  render();
};

const applySafeAreaBottom = (ctx: { safeAreaInsets?: { bottom?: number } } | null | undefined) => {
  const bottom = ctx?.safeAreaInsets?.bottom;
  if (typeof bottom === 'number' && Number.isFinite(bottom) && bottom >= 0) {
    document.documentElement.style.setProperty('--mw-safe-bottom', `${bottom}px`);
  }
};

app.onhostcontextchanged = (ctx) => {
  if (ctx?.theme) applyDocumentTheme(ctx.theme);
  if (ctx?.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
  applySafeAreaBottom(ctx);
  syncLayoutMode();
};

render();

await app.connect();
const hostCtx = app.getHostContext();
if (hostCtx?.theme) applyDocumentTheme(hostCtx.theme);
if (hostCtx?.styles?.variables) applyHostStyleVariables(hostCtx.styles.variables);
applySafeAreaBottom(hostCtx);
state.hostCaps = app.getHostCapabilities() || {};
syncLayoutMode(true);

// Fallback bootstrap if view opened before receiving an initial toolresult
window.setTimeout(() => {
  if (!sawToolResult && !state.snapshot) {
    handleRefresh();
  }
}, 450);
