import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import esbuild from 'esbuild';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT = path.resolve(__dirname, '..');

export async function buildUiHtml() {
  const jsOut = await esbuild.build({
    entryPoints: [path.join(ROOT, 'src', 'app-client.js')],
    bundle: true,
    minify: true,
    format: 'esm',
    target: ['es2022'],
    write: false,
  });

  const cssOut = await esbuild.build({
    entryPoints: [path.join(ROOT, 'src', 'app-styles.css')],
    bundle: true,
    minify: true,
    write: false,
  });

  const jsCode = jsOut.outputFiles[0].text.replace(/<\/script/gi, '<\\/script');
  const cssCode = cssOut.outputFiles[0].text.replace(/<\/style/gi, '<\\/style');

  const html = `<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>音愿迷你调音台 · MuseWish Studio</title>
  <style>${cssCode}</style>
</head>
<body>
  <div id="app"></div>
  <script type="module">${jsCode}</script>
</body>
</html>
`;

  const sizeBytes = Buffer.byteLength(html, 'utf8');
  if (sizeBytes >= 10 * 1024 * 1024) {
    throw new Error(`dist/app.html exceeds 10 MiB MCP App resource limit (${sizeBytes} bytes)`);
  }
  return html;
}

if (process.argv[1] && path.resolve(process.argv[1]) === __filename) {
  const mode = process.argv[2];
  if (process.argv.length > 3 || (mode !== undefined && mode !== '--check')) {
    throw new Error('Usage: node plugin/scripts/build-ui.mjs [--check]');
  }

  const html = await buildUiHtml();
  const sizeBytes = Buffer.byteLength(html, 'utf8');
  if (mode === '--check') {
    console.log('Verified self-contained MCP UI (' + sizeBytes + ' bytes).');
  } else {
    const distDir = path.join(ROOT, 'dist');
    fs.mkdirSync(distDir, { recursive: true });
    const outPath = path.join(distDir, 'app.html');
    fs.writeFileSync(outPath, html, 'utf8');
    console.log('Built ' + outPath + ' (' + (sizeBytes / 1024).toFixed(1) + ' KB)');
  }
}
