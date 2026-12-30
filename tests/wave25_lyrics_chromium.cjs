'use strict';
// Real Chromium regression for MuseWish Studio 歌词 (Lyrics) tab across dark/light themes.
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { mkdtempSync, readFileSync, rmSync } = require('node:fs');
const { createServer } = require('node:http');
const { tmpdir } = require('node:os');
const { join, resolve } = require('node:path');
const { setTimeout: sleep } = require('node:timers/promises');
const { runInNewContext } = require('node:vm');

const chromeExecutable = process.argv[2];
const root = resolve(__dirname, '..');
const esbuild = require(join(root, 'plugin/node_modules/esbuild'));
const compiled = esbuild.buildSync({
  absWorkingDir: root,
  entryPoints: ['frontend/src/music.ts'],
  bundle: true,
  format: 'cjs',
  platform: 'node',
  write: false,
}).outputFiles[0].text;
const fixtureModule = { exports: {} };
runInNewContext(compiled, { module: fixtureModule, exports: fixtureModule.exports });
const fixture = JSON.parse(JSON.stringify(fixtureModule.exports.buildSandboxProject()));
fixture.isSandbox = false;
fixture.project_id = 'mw_lyrics_regression';
fixture.revision = 3;
const verse = fixture.blueprint.sections.find((s) => s.kind === 'Verse') || fixture.blueprint.sections[0];
verse.lyrics_lines = ['便利店门口半罐温汽水', '末班电车扶手晃着晚风'];

const files = new Map([
  ['/', 'index.html'],
  ['/styles.css', 'styles.css'],
  ['/studio.js', 'studio.js'],
  ['/web_synth.js', 'web_synth.js'],
  ['/performance.js', 'performance.js'],
  ['/mv_exporter.js', 'mv_exporter.js'],
]);
function json(res, data, status = 200) {
  res.writeHead(status, { 'Content-Type': 'application/json' });
  res.end(JSON.stringify(data));
}
const server = createServer((req, res) => {
  const path = new URL(req.url, 'http://127.0.0.1').pathname;
  if (req.method === 'GET' && files.has(path)) {
    const file = files.get(path);
    const kind = path === '/' ? 'text/html' : path === '/styles.css' ? 'text/css' : 'text/javascript';
    res.writeHead(200, { 'Content-Type': kind + '; charset=utf-8', 'Cache-Control': 'no-store' });
    res.end(readFileSync(join(root, 'frontend', file)));
    return;
  }
  if (req.method === 'GET' && path === '/api/projects') {
    return json(res, { projects: [{ project_id: fixture.project_id, title: 'Lyrics QA Fixture' }] });
  }
  if (req.method === 'GET' && path === '/api/projects/' + fixture.project_id) {
    return json(res, { project: fixture, artifact_urls: {} });
  }
  if (req.method === 'GET' && path === '/api/live-events') {
    res.writeHead(200, { 'content-type': 'text/event-stream' });
    res.end('');
    return;
  }
  if (req.method === 'POST' && path === '/api/ui-focus') {
    req.resume();
    return json(res, { ok: true });
  }
  req.resume();
  return json(res, {});
});

let seq = 0;
let sock;
let chrome;
const pending = new Map();
const profile = mkdtempSync(join(tmpdir(), 'mws-lyrics-chromium-'));

async function poll(check, label, limit = 8000) {
  const until = Date.now() + limit;
  let last;
  do {
    try {
      const val = await check();
      if (val) return val;
    } catch (err) {
      last = err;
    }
    await sleep(60);
  } while (Date.now() < until);
  throw Error(label + (last ? ': ' + last.message : ''));
}

function cdp(method, params = {}) {
  return new Promise((accept, reject) => {
    const id = ++seq;
    const timeout = setTimeout(() => {
      pending.delete(id);
      reject(Error('CDP timed out: ' + method));
    }, 6000);
    pending.set(id, (msg) => {
      clearTimeout(timeout);
      msg.error ? reject(Error(msg.error.message)) : accept(msg.result);
    });
    sock.send(JSON.stringify({ id, method, params }));
  });
}

async function evaluate(expression) {
  const res = await cdp('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
  if (res.exceptionDetails) {
    throw Error(res.exceptionDetails.exception?.description || res.exceptionDetails.text);
  }
  return res.result.value;
}

async function run() {
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  const appUrl = 'http://127.0.0.1:' + server.address().port;
  chrome = spawn(
    chromeExecutable,
    [
      '--headless=new',
      '--no-sandbox',
      '--disable-dev-shm-usage',
      '--disable-background-networking',
      '--disable-component-update',
      '--disable-breakpad',
      '--disable-crash-reporter',
      '--no-first-run',
      '--no-default-browser-check',
      '--mute-audio',
      '--window-size=1280,800',
      '--remote-debugging-address=127.0.0.1',
      '--remote-debugging-port=0',
      '--user-data-dir=' + profile,
      'about:blank',
    ],
    { stdio: 'ignore', detached: process.platform !== 'win32' }
  );
  const target = await poll(async () => {
    const devToolsActive = join(profile, 'DevToolsActivePort');
    const [portLine] = readFileSync(devToolsActive, 'utf8').trim().split(/\r?\n/);
    const resp = await fetch('http://127.0.0.1:' + portLine + '/json/list');
    const pages = await resp.json();
    return pages.find((p) => p.type === 'page' && p.webSocketDebuggerUrl);
  }, 'DevTools target');

  sock = new WebSocket(target.webSocketDebuggerUrl);
  await once(sock, 'open');
  sock.addEventListener('message', (ev) => {
    const msg = JSON.parse(String(ev.data));
    const cb = pending.get(msg.id);
    if (cb) {
      pending.delete(msg.id);
      cb(msg);
    }
  });

  await cdp('Page.enable');
  await cdp('Runtime.enable');
  await cdp('Emulation.setDeviceMetricsOverride', { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await cdp('Page.navigate', { url: appUrl });
  await poll(() => evaluate('Boolean(document.getElementById("tab-btn-lyrics") && window.__museStore)'), 'studio booted');

  for (const theme of ['obsidian', 'silver']) {
    await evaluate(`document.documentElement.setAttribute("data-theme", ${JSON.stringify(theme)})`);
    await evaluate('document.getElementById("tab-btn-lyrics").click()');
    await sleep(120);
    const report = await evaluate(`(() => {
      const btn = document.getElementById('tab-btn-lyrics');
      const panel = document.getElementById('panel-lyrics');
      const list = document.getElementById('lyrics-lines-list');
      const saveBtn = document.getElementById('btn-save-lyrics');
      const pills = document.getElementById('lyrics-section-pills');
      const panelRect = panel ? panel.getBoundingClientRect() : null;
      const saveRect = saveBtn ? saveBtn.getBoundingClientRect() : null;
      return {
        selected: btn?.getAttribute('aria-selected'),
        panelActive: Boolean(panel && panel.classList.contains('active') && getComputedStyle(panel).display !== 'none'),
        panelW: panelRect?.width || 0,
        panelH: panelRect?.height || 0,
        saveVisible: Boolean(saveRect && saveRect.width > 20 && saveRect.height >= 20),
        pillCount: pills ? pills.querySelectorAll('button').length : 0,
        lineInputs: list ? list.querySelectorAll('input, textarea, .lyric-line-row, .lyric-row').length : 0,
        listText: (list?.textContent || '').trim(),
        listValues: list ? [...list.querySelectorAll('input, textarea')].map(el => el.value).join('|') : '',
        overflowX: document.documentElement.scrollWidth > document.documentElement.clientWidth,
        panelOverflowX: panel ? panel.scrollWidth > panel.clientWidth + 1 : true,
      };
    })()`);
    assert.equal(report.selected, 'true', theme + ': lyrics tab not aria-selected');
    assert.equal(report.panelActive, true, theme + ': #panel-lyrics not active/visible');
    assert.ok(report.panelW > 300 && report.panelH > 150, theme + ': #panel-lyrics collapsed');
    assert.equal(report.saveVisible, true, theme + ': #btn-save-lyrics not visible');
    assert.ok(report.pillCount >= 1, theme + ': lyrics section pills missing');
    assert.ok(report.lineInputs >= 1, theme + ': lyrics lines list empty');
    assert.ok(
      (report.listText + '|' + report.listValues).includes('温汽水'),
      theme + ': lyric fixture line not rendered'
    );
    assert.equal(report.overflowX, false, theme + ': root horizontal overflow on lyrics tab');
    assert.equal(report.panelOverflowX, false, theme + ': #panel-lyrics horizontal overflow');
  }
  console.log('WAVE25_LYRICS_BROWSER_PASS');
}

run()
  .catch((err) => {
    console.error(err);
    process.exitCode = 1;
  })
  .finally(() => {
    try { sock?.close(); } catch {}
    try { chrome?.kill(); } catch {}
    try { server.close(); } catch {}
    try { rmSync(profile, { recursive: true, force: true }); } catch {}
  });
