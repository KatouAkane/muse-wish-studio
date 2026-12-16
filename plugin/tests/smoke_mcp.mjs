// Exercise the production stdio server, built UI and engine CAS with a synthetic project.
import assert from 'node:assert/strict';
import {existsSync} from 'node:fs';
import {mkdtemp, mkdir, readFile, rm, writeFile} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const selfPlugin = fileURLToPath(new URL('../',import.meta.url));
const candidateWs = fileURLToPath(new URL('../../',import.meta.url));
const workspace = process.env.MUSEWISH_WORKSPACE
  || (existsSync(path.join(candidateWs,'studio_cli.py')) ? candidateWs : 'd:\\ai\\gemini\\Software Engineering\\projects\\muse-wish-studio');
const root = process.argv[2] ? path.resolve(process.argv[2]) : selfPlugin;
const sourceSmoke = path.resolve(root) === path.resolve(selfPlugin);
const VERSION = '5.0.0';
const APP_URI = 'ui://muse-wish-studio/app.html';
const APP_MIME = 'text/html;profile=mcp-app';
const TOOLS = [
  'musewish_ensure_studio_server', 'musewish_free_vram', 'musewish_get_audio_snippet',
  'musewish_get_project_detail', 'musewish_list_projects', 'musewish_quick_wish',
  'musewish_reroll_track', 'musewish_run_qa', 'musewish_set_engine',
  'musewish_toggle_section_lock', 'open_musewish_console',
];

async function pinnedUi() {
  const json = async (name) => JSON.parse(await readFile(path.join(root, name), 'utf8'));
  const [manifest, pkg, lock, appSource] = await Promise.all([
    json('plugin.json'), json('package.json'), json('package-lock.json'),
    readFile(path.join(root, 'src/app/controller.ts'), 'utf8'),
  ]);
  for (const meta of [manifest, pkg, lock, lock.packages['']]) {
    assert.equal(meta.name, 'muse-wish-studio');
    assert.equal(meta.version, VERSION);
  }
  assert.ok(appSource.includes("new App({ name: '音愿迷你调音台', version: '5.0.0' }, {})"),
    'MCP App product identity does not match the plugin version');

  const {buildUiHtml} = await import('../scripts/build-ui.mjs');
  const html = await buildUiHtml();
  assert.ok(Buffer.byteLength(html, 'utf8') < 10 * 1024 * 1024);
  assert.ok(html.includes('<div id="app"></div>'));
  assert.match(html, /\bversion:\s*["']5\.0\.0["']/);
  assert.match(html, /\n  <style>[\s\S]+<\/style>/);
  assert.match(html, /\n  <script type="module">[\s\S]+<\/script>/);
  assert.doesNotMatch(html, /<(?:script|link)\b[^>]*\b(?:src|href)\s*=/i);
  return html;
}

async function checkResource(client, html) {
  const server = client.getServerVersion();
  assert.equal(server?.name, 'muse-wish-studio');
  assert.equal(server?.version, VERSION);
  const listed = await client.listTools();
  assert.equal(listed.nextCursor, undefined);
  assert.deepEqual(listed.tools.map((tool) => tool.name).sort(), TOOLS);
  const open = listed.tools.find((tool) => tool.name === 'open_musewish_console');
  assert.equal(open._meta?.ui?.resourceUri, APP_URI);
  assert.deepEqual(open._meta?.['com.google.antigravity/ui']?.entrypoints, [
    {type: 'aux_pane', title: '音愿迷你调音台'},
    {type: 'global', title: '音愿工坊'},
  ]);
  const resources = await client.listResources();
  assert.equal(resources.nextCursor, undefined);
  assert.deepEqual(resources.resources.map(({uri, mimeType}) => ({uri, mimeType})),
    [{uri: APP_URI, mimeType: APP_MIME}]);
  const resource = await client.readResource({uri: APP_URI});
  assert.equal(resource.contents.length, 1);
  const {uri, mimeType, text} = resource.contents[0];
  assert.equal(uri, APP_URI);
  assert.equal(mimeType, APP_MIME);
  assert.ok(text === html, 'MCP resource did not return the exact built HTML');
  console.log('MCP v5.0.0 stdio identity, 11 tools, aux_pane/global and built UI resource passed');
}

const load = createRequire(path.join(root,'package.json'));
const {Client} = load('@modelcontextprotocol/sdk/client/index.js');
const {StdioClientTransport} = load('@modelcontextprotocol/sdk/client/stdio.js');
const tmp = await mkdtemp(path.join(tmpdir(),'mw-engine-'));
const client = new Client({name:'musewish-engines',version:'3.0.0'},{capabilities:{}});
try {
  const projects = path.join(tmp,'projects');
  const data = path.join(tmp,'data');
  const home = path.join(tmp, 'home');
  const models = path.join(tmp, 'models');
  const exchange = path.join(tmp, 'exchange');
  await Promise.all([projects, data, home, models, exchange].map((dir) => mkdir(dir)));
  const env = {...process.env,
    HOME: home, USERPROFILE: home, XDG_CONFIG_HOME: home, XDG_DATA_HOME: data,
    MUSEWISH_CONTROL_DIR: path.join(tmp, 'control'), MUSEWISH_MODELS_DIR: models,
    MUSEWISH_GPU_EXCHANGE_DIR: exchange,
  };
  for (const name of ['OPENAI_API_KEY', 'OPENAI_BASE_URL', 'OPENAI_MODEL',
    'MUSEWISH_WORKER_TOKEN', 'MUSEWISH_REMOTE_GPU_URL']) delete env[name];
  const html = sourceSmoke ? await pinnedUi() : null;
  if (html !== null) {
    env.MUSEWISH_APP_HTML = path.join(tmp, 'app.html');
    await writeFile(env.MUSEWISH_APP_HTML, html, {encoding: 'utf8', flag: 'wx'});
  }
  await client.connect(new StdioClientTransport({
    command:process.execPath,
    args:[path.join(root,'server/index.mjs'),'--workspace='+workspace,
          '--projects-dir='+projects,'--data-dir='+data,'--studio-url=http://127.0.0.1:19998'],
    env,
  }));
  if (html !== null) await checkResource(client, html);
  const wish = await client.callTool({name:'musewish_quick_wish',
    arguments:{wishText:'雨后的河岸',pack:'citypop_1984',form:'sketch_45s',render:false}});
  assert.ok(!wish.isError);
  const {project_id,revision} = wish.structuredContent.active_project;
  const change = {name:'musewish_set_engine',
    arguments:{projectId:project_id,expectedRevision:revision,engine:'cosyvoice_2'}};
  const result = await client.callTool(change);
  assert.ok(!result.isError);
  assert.equal(result.structuredContent.active_project.engine_mode,'cosyvoice_2');
  assert.equal(result.structuredContent.active_project.revision,revision+1);
  assert.ok([0,1,2].includes(result.structuredContent.tier));
  await assert.rejects(async()=>{
    const stale = await client.callTool(change);
    if (stale.isError) throw new Error('revision conflict');
  },/revision conflict|conflict for project/i);
  console.log('MCP engine switch, tier and stale revision rejection passed');
} finally {
  try { await client.close(); }
  finally { await rm(tmp,{recursive:true,force:true,maxRetries:3}); }
}
