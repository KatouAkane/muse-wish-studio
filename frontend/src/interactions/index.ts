import type { StudioRuntime } from '../runtime.js';
import type { InteractionPorts } from './ports.js';
import { installNavigation } from './navigation.js';
import { installVisual } from './visual.js';
import { installPiano } from './piano.js';
import { installProjectView } from './project-view.js';
import { installEditorView } from './editor-view.js';
import { installMixerView } from './mixer-view.js';
import { installModals } from './modals.js';
import { installWaveform } from './waveform.js';
import { installTools } from './tools.js';
import { installEvents } from './events.js';

export type { InteractionPorts } from './ports.js';

/** Register closures for one studio without touching the DOM or starting playback. */
export function installInteractions(scope: StudioRuntime): InteractionPorts {
  Object.assign(scope, installNavigation(scope));
  Object.assign(scope, installVisual(scope));
  Object.assign(scope, installPiano(scope));
  Object.assign(scope, installProjectView(scope));
  Object.assign(scope, installEditorView(scope));
  Object.assign(scope, installMixerView(scope));
  Object.assign(scope, installModals(scope));
  Object.assign(scope, installWaveform(scope));
  Object.assign(scope, installTools(scope));
  Object.assign(scope, installEvents(scope));
  return scope;
}
