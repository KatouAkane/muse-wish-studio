import { applyDocumentTheme, applyHostStyleVariables } from '@modelcontextprotocol/ext-apps';
import { app, applySnapshot, attachRenderer, handleRefresh, state } from './app/controller.js';
import type { SidebarSnapshot } from './app/contracts.js';
import { render } from './app/render.js';

attachRenderer(render);
let sawToolResult = false;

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

app.onhostcontextchanged = (ctx) => {
  if (ctx?.theme) applyDocumentTheme(ctx.theme);
  if (ctx?.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
};

render();

await app.connect();
const hostCtx = app.getHostContext();
if (hostCtx?.theme) applyDocumentTheme(hostCtx.theme);
if (hostCtx?.styles?.variables) applyHostStyleVariables(hostCtx.styles.variables);
state.hostCaps = app.getHostCapabilities() || {};
render();

// Fallback bootstrap if view opened before receiving an initial toolresult
window.setTimeout(() => {
  if (!sawToolResult && !state.snapshot) {
    handleRefresh();
  }
}, 450);
