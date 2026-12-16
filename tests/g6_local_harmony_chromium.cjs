"use strict";
// Real packaged native studio and FastAPI; the one delay below holds a real response, not mock data.
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const {mkdtempSync, readFileSync, rmSync} = require("node:fs");
const {tmpdir} = require("node:os");
const {join} = require("node:path");

const [chromeBin, origin, pid, initial] = process.argv.slice(2);
assert.match(origin, /^http:\/\/127\.0\.0\.1:[1-9][0-9]*$/);
assert.match(pid, /^[A-Za-z0-9_-]+$/);
const rev = Number(initial);
assert.ok(Number.isSafeInteger(rev)&&rev>0);
const root = "/api/projects/"+pid;
const context = root+"/retained-harmony-context";
const harmony = root+"/retained-harmony";
const wide = root+"/wide-vocal-pocket";
const profile = mkdtempSync(join(tmpdir(),"musewish-local-fx-"));
const pending=new Map(), requests=[], dialogs=[], answers=[], responses=new Map();
let chrome, socket, counter=0, problem=null, phase="sandboxed Chrome startup", foreign=0;

async function poll(fn,limit=10000){
  const end=Date.now()+limit;
  while(Date.now()<end){
    if(problem) throw problem;
    const result=await fn();
    if(result) return result;
    await new Promise(resolve=>setTimeout(resolve,45));
  }
  throw Error("Timeout at "+phase);
}
function cdp(method,params={}){
  const id=++counter;
  return new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>{pending.delete(id);reject(Error("CDP timeout: "+method));},15000);
    pending.set(id,packet=>{clearTimeout(timer);packet.error?reject(Error(packet.error.message)):resolve(packet.result);});
    socket.send(JSON.stringify({id,method,params}));
  });
}
function incoming(event){
  const o=JSON.parse(event.data);
  const f=pending.get(o.id);
  if(f){pending.delete(o.id);f(o);return;}
  if(o.method==="Page.javascriptDialogOpening"){
    dialogs.push(o.params.message);
    const accept=answers.shift();
    if(typeof accept!=="boolean") problem=Error("Unexpected native confirmation");
    cdp("Page.handleJavaScriptDialog",{accept:accept===true}).catch(e=>{problem=e;});
  }
  if(o.method==="Network.requestWillBeSent"){
    const req=o.params.request, url=new URL(req.url);
    if(["http:","https:"].includes(url.protocol) && url.origin!==origin) foreign++;
    if(url.origin===origin && [context,harmony,wide].includes(url.pathname))
      requests.push({path:url.pathname,method:req.method,id:o.params.requestId,body:req.postData});
  }
  if(o.method==="Network.responseReceived" && requests.some(r=>r.id===o.params.requestId))
    responses.set(o.params.requestId,o.params.response.status);
}
async function read(expression){
  const result=await cdp("Runtime.evaluate",{expression,returnByValue:true,awaitPromise:true});
  if(result.exceptionDetails) throw Error("Page observation failed at "+phase);
  return result.result.value;
}
async function click(selector){
  const pt=await read(`(()=>{const el=document.querySelector(${JSON.stringify(selector)});
    if(!el||el.disabled||!el.getClientRects().length)return null;
    el.scrollIntoView({block:"center",inline:"center"});
    const r=el.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2};})()`);
  assert.ok(pt,"Expected an enabled control at "+phase);
  for(const type of ["mousePressed","mouseReleased"])
    await cdp("Input.dispatchMouseEvent",{type,button:"left",clickCount:1,...pt});
}
async function choose(selector, expected){
  assert.equal(await read(`(()=>{const el=document.querySelector(${JSON.stringify(selector)});
    if(!el||el.disabled)return false;el.focus();return document.activeElement===el;})()`),true);
  for(const [key,code,virtual] of [["Home","Home",36],["ArrowDown","ArrowDown",40]])
    for(const type of ["keyDown","keyUp"])
      await cdp("Input.dispatchKeyEvent",{type,key,code,windowsVirtualKeyCode:virtual,nativeVirtualKeyCode:virtual});
  await poll(()=>read(`document.querySelector(${JSON.stringify(selector)}).value===${JSON.stringify(expected)}`));
}
const posts=()=>requests.filter(x=>x.method==="POST");
const lastContext=()=>requests.filter(x=>x.path===context).at(-1);
const currentRevision=()=>read("window.__museStore.state.currentProject.revision");

async function run(){
  chrome=spawn(chromeBin,["--headless=new","--disable-dev-shm-usage","--disable-background-networking",
    "--disable-component-update","--disable-breakpad","--disable-crash-reporter","--no-first-run",
    "--no-default-browser-check","--mute-audio","--remote-debugging-address=127.0.0.1","--remote-debugging-port=0",
    "--user-data-dir="+profile,"about:blank"],{stdio:"ignore",detached:process.platform!=="win32"});
  chrome.on("error",e=>{problem=e;});
  const target=await poll(async()=>{
    if(chrome.exitCode!==null) throw Error("Sandboxed Chromium exited before startup");
    try {
      const port=Number(readFileSync(join(profile,"DevToolsActivePort"),"utf8").split("\n")[0]);
      if(!Number.isInteger(port)||port<1||port>65535) return null;
      const pages=await (await fetch("http://127.0.0.1:"+port+"/json/list",{signal:AbortSignal.timeout(700)})).json();
      return pages.find(x=>x.type==="page")?.webSocketDebuggerUrl;
    } catch { return null; }
  },17000);
  assert.match(target,/^ws:\/\/127\.0\.0\.1:[0-9]+\//);
  socket=new WebSocket(target);
  socket.addEventListener("message",incoming);
  socket.addEventListener("error",()=>{problem=Error("Local CDP socket failed");});
  await poll(()=>socket.readyState===WebSocket.OPEN);
  await cdp("Page.enable"); await cdp("Network.enable");
  await cdp("Emulation.setDeviceMetricsOverride",{width:1440,height:960,mobile:false,deviceScaleFactor:1});
  await cdp("Page.navigate",{url:origin});
  phase="real mounted native studio";
  await poll(()=>read(`window.__museStore?.state.currentProject?.project_id===${JSON.stringify(pid)}
    && !window.__museStore.state.busy`),17000);
  assert.equal(await currentRevision(),rev);
  assert.equal(await read("document.querySelector('script[src^=\"/performance.js?\"]')!==null"),true);
  await click("#tab-btn-pianoroll");
  await choose("#pitch-mode","pitch");
  await poll(()=>read("!document.querySelector('#harmony-check').disabled"));
  assert.equal(await read("document.querySelector('#harmony-apply').disabled"),true);

  phase="stale real context while selecting another section";
  assert.equal(await read(`(()=>{const original=window.fetch, wanted=${JSON.stringify(context)};
    window.fetch=async (...args)=>{
      const res=await original(...args);
      if(new URL(args[0],location.href).pathname===wanted && !window.releaseHarmonyContext){
        await new Promise(resolve=>{window.releaseHarmonyContext=()=>{
          window.fetch=original; delete window.releaseHarmonyContext; resolve();
        };});
      }
      return res;
    };return true;})()`),true);
  await click("#harmony-check");
  await poll(()=>read("typeof window.releaseHarmonyContext==='function'"));
  await click("#roll-section-pills button:nth-child(2)");
  await poll(()=>read("window.__museStore.state.activeSectionId==='outside'"));
  await read("window.releaseHarmonyContext(); true");
  await poll(()=>read("document.querySelector('#harmony-take').options.length===1 && document.querySelector('#harmony-apply').disabled"));
  assert.equal(posts().length,0);
  await click("#roll-section-pills button:first-child");
  await poll(()=>read("window.__museStore.state.activeSectionId==='tone'"));
  phase="scoped actual context and no implicit selection";
  await click("#harmony-check");
  await poll(()=>read("document.querySelector('#harmony-take').options.length===2"));
  assert.equal(responses.get(lastContext().id),200);
  assert.equal(await read("document.querySelector('#harmony-take').value"),"");
  assert.equal(await read("document.querySelector('#harmony-apply').disabled"),true);
  assert.equal(await read("!/[0-9a-f]{64}/.test(document.querySelector('#local-vocal-fx').outerHTML)"),true);
  await choose("#harmony-take","1");

  phase="deny synthetic click and human cancellation";
  await read("document.querySelector('#harmony-apply').click(); true");
  assert.equal(dialogs.length,0);
  assert.equal(posts().length,0);
  answers.push(false);
  await click("#harmony-apply");
  await poll(()=>read("document.querySelector('#local-vocal-fx-status').textContent.includes('已取消')"));
  assert.equal(posts().length,0);
  assert.equal(await currentRevision(),rev);

  phase="confirmed actual Harmony POST";
  answers.push(true);
  await click("#harmony-apply");
  await poll(async()=>await currentRevision()===rev+1,24000);
  assert.equal(posts().length,1);
  const first=posts()[0], body=JSON.parse(first.body);
  assert.equal(first.path,harmony);
  assert.equal(responses.get(first.id),200);
  assert.deepEqual(Object.keys(body).sort(),["confirm_apply","revision","section_id","take_sha256"]);
  assert.equal(body.confirm_apply,true); assert.equal(body.revision,rev); assert.equal(body.section_id,"tone");
  assert.match(body.take_sha256,/^[0-9a-f]{64}$/);
  assert.equal(await read("document.querySelector('#pitch-player').paused"),true);

  phase="separate confirmed whole-song wide pocket POST";
  await poll(()=>read("!document.querySelector('#wide-pocket-apply').disabled"));
  answers.push(true);
  await click("#wide-pocket-apply");
  await poll(async()=>await currentRevision()===rev+2,24000);
  assert.equal(posts().length,2);
  const second=posts()[1];
  assert.equal(second.path,wide);
  assert.equal(responses.get(second.id),200);
  assert.deepEqual(JSON.parse(second.body),{revision:rev+1,confirm_apply:true});
  assert.equal(await read("document.querySelector('#pitch-player').paused"),true);
  assert.equal(dialogs.length,3);
  assert.ok(dialogs[0].includes("本")||dialogs[0].includes("当前段落"));
  assert.ok(dialogs[2].includes("全曲"));
  assert.equal(foreign,0);
  await poll(()=>read("!document.querySelector('#harmony-check').disabled"));
  await click("#harmony-check");
  await poll(()=>responses.get(lastContext().id)===409);
  assert.equal(await read("document.querySelector('#harmony-apply').disabled"),true);
  assert.equal(posts().length,2);
  console.log("G6_LOCAL_VOCAL_BROWSER_PASS");
}

run().catch(error=>{
  console.error("Local vocal Chromium fixture:",phase,error.name, String(error.message||"assertion").replace(/[0-9a-f]{64}/g,"[redacted]").slice(0,400));
  process.exitCode=1;
}).finally(async()=>{
  if(socket?.readyState===WebSocket.OPEN){void cdp("Browser.close").catch(()=>{});socket.close();}
  if(chrome?.pid && chrome.exitCode===null) {
    try { if(process.platform!=="win32") process.kill(-chrome.pid,"SIGTERM"); else chrome.kill(); } catch {}
  }
  await new Promise(resolve=>setTimeout(resolve,100));
  try{rmSync(profile,{force:true,recursive:true,maxRetries:4,retryDelay:50});}catch{}
  for(const [id,resolve] of pending){resolve({error:{message:"Browser closed"}});pending.delete(id);}
});
