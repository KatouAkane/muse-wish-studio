import { spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../../', import.meta.url));
const tsc = 'plugin/node_modules/typescript/bin/tsc';
if (!existsSync(new URL('../../' + tsc, import.meta.url))) {
  throw new Error('Install the locked build tools first: npm ci --prefix plugin');
}

for (const args of [
  [tsc, '-p', 'frontend/tsconfig.contracts.json'],
  [tsc, '-p', 'frontend/tsconfig.json'],
  [tsc, '-p', 'plugin/tsconfig.json'],
  ['plugin/scripts/build-studio.mjs', '--check'],
  ['plugin/scripts/build-ui.mjs', '--check'],
  ['plugin/tests/smoke_mcp.mjs'],
]) {
  const run = spawnSync(process.execPath, args, { cwd: root, stdio: 'inherit', env: { ...process.env, MUSEWISH_WORKSPACE: root } });
  if (run.error) throw run.error;
  if (run.status !== 0) throw new Error('Frontend verification failed: ' + args.join(' '));
  if (args[0] === tsc) console.log('TypeScript checked ' + args[2]);
}
