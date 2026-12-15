// Exercise the engine selector against an isolated MCP project and a real CLI.
import assert from 'node:assert/strict';
import {existsSync} from 'node:fs';
import {mkdtemp, mkdir, rm} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const selfPlugin = fileURLToPath(new URL('../',import.meta.url));
const candidateWs = fileURLToPath(new URL('../../',import.meta.url));
const workspace = process.env.MUSEWISH_WORKSPACE
  || (existsSync(path.join(candidateWs,'studio_cli.py')) ? candidateWs : 'd:\\ai\\gemini\\Software Engineering\\projects\\muse-wish-studio');
const root = process.argv[2] ? path.resolve(process.argv[2]) : selfPlugin;
const load = createRequire(path.join(root,'package.json'));
const {Client} = load('@modelcontextprotocol/sdk/client/index.js');
const {StdioClientTransport} = load('@modelcontextprotocol/sdk/client/stdio.js');
const tmp = await mkdtemp(path.join(tmpdir(),'mw-engine-'));
const client = new Client({name:'musewish-engines',version:'3.0.0'},{capabilities:{}});
try {
  const projects = path.join(tmp,'projects');
  const data = path.join(tmp,'data');
  await mkdir(projects);
  await mkdir(data);
  await client.connect(new StdioClientTransport({
    command:process.execPath,
    args:[path.join(root,'server/index.mjs'),'--workspace='+workspace,
          '--projects-dir='+projects,'--data-dir='+data,'--studio-url=http://127.0.0.1:19998'],
    env:{...process.env,MUSEWISH_CONTROL_DIR:path.join(tmp,'control')},
  }));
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
