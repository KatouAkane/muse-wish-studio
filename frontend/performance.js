/* Live performance, score-guided tuner, Bunko and album controls. */
(() => {
  "use strict";
  let ui, cast=[], selected=null, artwork=null, capture=null, signature="", pitchKey="", measured, drag, activeTakes={};
  const $=id=>ui?.byId?.(id);
  const value=id=>$(id)?.value||"";
  const project=()=>ui?.state?.currentProject;
  const base=p=>"/api/projects/"+encodeURIComponent(p.project_id);
  const on=(id,event,fn)=>$(id)?.addEventListener?.(event,e=>guard(()=>fn(e)));
  async function guard(fn) {
    try { await fn(); } catch(e) { ui.showToast(e.message,"warn"); }
  }
  function options(el,rows) {
    if (!el?.replaceChildren) return;
    const previous=el.value;
    el.replaceChildren(...rows.map(([key,label])=>new Option(label,key)));
    if(rows.some(([key])=>key===previous)) el.value=previous;
  }
  async function raw(path,data) {
    const res=await fetch(path,{method:"POST",body:data,headers:{"Content-Type":"application/octet-stream"}});
    const body=await res.json();
    if(!res.ok) throw Error(body.detail||"导入失败");
    return body;
  }
  async function image(file) {
    if(!file || file.size>32*1024**2) throw Error("请选择 32 MiB 内的 PNG 或 JPEG");
    const head=new Uint8Array(await file.slice(0,8).arrayBuffer());
    if(!(head[0]===255&&head[1]===216&&head[2]===255 || head.join()==="137,80,78,71,13,10,26,10")) throw Error("图片格式错误");
    const bitmap=await createImageBitmap(file);
    try {
      if(bitmap.width*bitmap.height>16777216) throw Error("图片超过 1600 万像素");
      const canvas=document?.createElement?.("canvas");
      canvas.width=bitmap.width; canvas.height=bitmap.height;
      canvas.getContext("2d")?.drawImage(bitmap,0,0);
      return await new Promise(resolve=>canvas.toBlob(resolve,"image/png"));
    } finally { bitmap.close(); }
  }
  async function character() {
    selected=cast[Number(value("dna-cast"))-1]||null;
    artwork=null;
    $("dna-ref").hidden=!selected;
    $("dna-note").textContent=selected?[selected.mode==="minor"?"推荐小调":"推荐大调",selected.locked_ref_image||"可选原画"].join(" · "):"";
    if(selected) {
      $("wish-input").value=selected.seed;
      $("wish-pack").value=selected.pack;
      const choice=selected;
      if(choice.locked_ref_image&&confirm("使用本地角色素材库中的 "+choice.locked_ref_image+" 作为新工程封面？")) {
        const res=await fetch("/api/wish/locked-reference/"+encodeURIComponent(choice.locked_ref_image));
        if(!res.ok) {ui.showToast("素材库未找到原画，请手动选择图片","warn");return;}
        const raster=await image(await res.blob());
        if(choice===selected) {artwork=raster;$("dna-note").textContent="已确认原画 · 新建歌曲时写入";}
      }
    }
  }
  async function attachCover(pid) {
    if(artwork) await raw("/api/projects/"+encodeURIComponent(pid)+"/cover",artwork);
  }
  function sync() {
    const p=project();
    syncPhrase();
    if(!ui || !p?.blueprint || !$("live-track")?.replaceChildren || typeof Option==="undefined") return;
    const k=p.project_id+":"+p.revision;
    if(signature!==k) {
      signature=k;
      options($("live-track"),p.blueprint.tracks_mix.map(t=>[t.name,t.name==="vocal"?"主唱 · vocal":t.name]));
      options($("live-range"),[["","全曲跟录"],...p.blueprint.sections.map(s=>[s.id,s.id+" · "+s.label])]);
      takes();
    }
    syncLocalFx();
    if(value("pitch-mode")==="pitch") guard(loadPitch);
  }
  function takes() {
    const p=project(),key=value("live-track")+":"+value("live-range");
    const n=p?.render_manifests?.audio?.takes?.[key]||0;
    const active=n?(Math.min(n,activeTakes[(p?.project_id||"")+":"+key]||n)):0;
    $("live-takes")?.replaceChildren?.(...Array.from({length:n},(_,i)=>{
      const b=document?.createElement?.("button"),isCur=active===i+1;
      b.type="button"; b.className=isCur?"btn-subtle active":"btn-subtle";
      b.setAttribute?.("aria-pressed",String(isCur));
      b.textContent="Take "+(i+1);
      b.onclick=()=>guard(()=>sendTake(null,i+1));
      return b;
    }));
    const player=$("live-player");
    if(player) {
      const hasTakes=n>0&&Boolean(ui?.state?.artifactUrls?.master_wav);
      player.hidden=!hasTakes;
      if(hasTakes&&!player.getAttribute?.("src")) player.src=ui.state.artifactUrls.master_wav;
    }
  }
  function target() {
    const p=project();
    if(!p?.render_manifests?.audio?.dry_digest) throw Error("请先渲染分轨");
    const track=value("live-track"),section=value("live-range");
    return {p,track,section};
  }
  function timing(bp,id) {
    const bar=(bp.time_sig==="4/4"?4:3)*60/bp.bpm;
    let start=0;
    for(const s of bp.sections) {
      if(s.id===id) return {start,length:s.bars*bar,bar};
      start+=s.bars*bar;
    }
    return {start:0,length:start,bar};
  }
  function stopMonitors() {
    releasePhrase();
    ui.stopPlayback();
    for(const id of ["live-player","pitch-player","mv-audio"]) $(id)?.pause?.();
  }
  function apply(res,p,section,autoplay=true) {
    if(project()?.project_id!==p.project_id) return;
    if(ui.getPendingSaveState?.()?.dirty || project()?.revision!==p.revision) {
      ui.showToast("音频已提交，保留当前编辑。请核对版本后重载工程。","warn");
      return;
    }
    stopMonitors();
    ui.applyProjectResponse(res);
    ui.renderAll();
    const audio=$(value("pitch-mode")==="pitch"?"pitch-player":"live-player");
    if(audio && res.artifact_urls?.master_wav) {
      audio.hidden=false;
      audio.src=res.artifact_urls.master_wav;
      audio.currentTime=timing(p.blueprint,section).start;
      if(autoplay) audio.play?.()?.catch?.(()=>{});
    }
    const g5=res.qa_report?.gates?.G5_acoustic_clarity;
    ui.showToast(g5?.passed?"已更新母带 · G5 通过":"母带已更新，请复核 G5",g5?.passed?"ok":"warn");
  }
  async function sendTake(data,take=0,t=target()) {
    const {p,track,section}=t;
    if(!take&&!data) return;
    if(ui.getPendingSaveState?.()?.dirty) throw Error("请先保存并渲染当前编曲");
    const key=track+":"+section;
    const query=new URLSearchParams({track,section,take,revision:p.revision,gate:value("live-gate"),
      auto:$("live-align")?.checked,offset:value("live-shift")});
    $("live-status").textContent="正在校验录音并重混…";
    try {
      const res=await raw(base(p)+"/takes?"+query,data);
      const total=res.project?.render_manifests?.audio?.takes?.[key]||1;
      activeTakes[p.project_id+":"+key]=take||total;
      apply(res,p,section);
      $("live-status").textContent="已应用 · Take "+(activeTakes[p.project_id+":"+key])+" · 偏移 "+res.offset_ms+" ms";
    } catch(e) { $("live-status").textContent=e.message; throw e; }
  }
  function pcm(data,sr) {
    const b=new ArrayBuffer(44+data.length*4),v=new DataView(b);
    const tag=(i,s)=>[...s].forEach((c,j)=>v.setUint8(i+j,c.charCodeAt(0)));
    tag(0,"RIFF");v.setUint32(4,b.byteLength-8,true);tag(8,"WAVEfmt ");
    v.setUint32(16,16,true);v.setUint16(20,3,true);v.setUint16(22,1,true);
    v.setUint32(24,sr,true);v.setUint32(28,sr*4,true);v.setUint16(32,4,true);v.setUint16(34,32,true);
    tag(36,"data");v.setUint32(40,b.byteLength-44,true);
    new Float32Array(b,44).set(data);
    return new Blob([b],{type:"audio/wav"});
  }
  async function record() {
    if(capture) {capture.cancel();return;}
    if(!await ui.ensureSavedBeforeAction("实录")) return;
    stopMonitors();
    const t=target(), bp=t.p.blueprint, {start,length,bar}=timing(bp,t.section);
    const ctx=new AudioContext(), sr=ctx.sampleRate;
    let mic,timer;
    $("live-start").disabled=true;
    try {
      await ctx.resume();
      await ctx.audioWorklet.addModule("/capture.js?v=4.0d");
      $("live-status").textContent="准备耳机伴奏…";
      const backing=await Promise.all(bp.tracks_mix.filter(s=>s.name!==t.track&&!s.mute).map(async s=>{
        const resp=await fetch(ui.state.artifactUrls["stem_"+s.name]);
        if(!resp.ok) throw Error("伴奏分轨不可用");
        const src=ctx.createBufferSource();
        src.buffer=await ctx.decodeAudioData(await resp.arrayBuffer());
        const gain=ctx.createGain();gain.gain.value=.55;
        src.connect(gain).connect(ctx.destination);
        return src;
      }));
      mic=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:false,
        noiseSuppression:Boolean($("live-noise")?.checked),autoGainControl:false}});
      const node=new AudioWorkletNode(ctx,"mw-capture");
      ctx.createMediaStreamSource(mic).connect(node).connect(ctx.destination);
      const count=Number(bp.time_sig.split("/")[0]),begin=ctx.currentTime+.3,zero=begin+bar;
      const data=new Float32Array(Math.ceil((length+.3)*sr));
      for(let i=0;i<count;i++) {
        const click=ctx.createOscillator(),g=ctx.createGain(),s=begin+i*bar/count;
        click.frequency.value=i?1100:1680;
        g.gain.setValueAtTime(.18,s);g.gain.exponentialRampToValueAtTime(.0001,s+.06);
        click.connect(g).connect(ctx.destination);click.start(s);click.stop(s+.07);
      }
      backing.forEach(s=>s.start(zero,start,length));
      $("live-start").textContent="取消录音";$("live-start").disabled=false;
      const done=await new Promise(resolve=>{
        capture={cancel:()=>resolve(false)};
        node.port.onmessage=e=>{
          const [frame,block]=e.data, pos=frame-Math.round(zero*sr);
          if(pos>=data.length) return resolve(true);
          if(pos+block.length>0) data.set(block.subarray(Math.max(0,-pos),data.length-pos),Math.max(0,pos));
        };
        mic.getTracks()[0].onended=()=>resolve(false);
        timer=setInterval(()=>{
          const time=ctx.currentTime-zero;
          $("live-status").textContent=time<0?"预备 · "+Math.ceil(-time*count/bar):"实录中 · "+time.toFixed(1)+" s";
        },100);
      });
      clearInterval(timer);mic.getTracks().forEach(s=>s.stop());
      $("live-start").disabled=true;
      if(done) await sendTake(pcm(data,sr),0,t);
      else $("live-status").textContent="已取消，本次未写入";
    } finally {
      capture=null;clearInterval(timer);mic?.getTracks?.().forEach(s=>s.stop());await ctx.close();
      $("live-start").disabled=false;$("live-start").textContent="开始实录";
    }
  }
  // Reserve a DSP slot for explicit edits. Superseded sections never start analysis.
  let pitchQueue = Promise.resolve();
  let pitchRequest = 0;
  async function loadPitch() {
    if(!project()?.blueprint || !$("pitch-canvas")?.getContext) return;
    const p=project(),cred=p.render_manifests?.audio;
    if(!cred?.dry_digest || cred.active_variant!==(p.active_variant||"A")) {
      pitchKey="";measured=null;syncPhrase();
      if($("pitch-note")) $("pitch-note").textContent="请先渲染当前工程";
      $("pitch-canvas").width=1;
      return;
    }
    const id=ui.state.activeSectionId,key=p.project_id+":"+p.revision+":"+id;
    if(key===pitchKey) return;
    const request = ++pitchRequest;
    pitchKey=key;
    measured=null;syncPhrase();
    $("pitch-note").textContent="测量 F0…";
    $("pitch-canvas").width=1;
    try {
      const current = () => request === pitchRequest && key === pitchKey;
      const analysis = pitchQueue.then(() => {
        if (current()) return ui.apiRequest(base(p)+"/vocal-pitch?section="+encodeURIComponent(id));
      });
      pitchQueue = analysis.then(() => {}, () => {});
      const data = await analysis;
      if (!current()) return;
      measured={...data, ...timing(p.blueprint,id),id,p,gen:cred.generation_id};
      syncPhrase();
      $("pitch-note").textContent=data.blobs.length?"拖动音块移调 · 细线为实测 F0":"该段未测到人声";
      $("pitch-player").src=ui.state.artifactUrls.master_wav;
      $("pitch-player").currentTime=measured.start;
      plot();
      const viewport=$("pitch-canvas")?.parentElement;
      if(viewport&&data.blobs.length) viewport.scrollTop=data.blobs.reduce((a,b)=>a+b.top,0)/data.blobs.length-viewport.clientHeight/2;
    } catch(e) {
      if (request !== pitchRequest || key !== pitchKey) return;
      pitchKey="";
      $("pitch-note").textContent="请先渲染当前工程";
      throw e;
    }
  }
  function plot() {
    const {start,length,blobs}=measured,c=$("pitch-canvas"),ctx=c?.getContext?.("2d");
    if(!ctx) return;
    const high=Math.ceil(Math.max(72,...blobs.map(b=>b.center)))+3;
    const cssW=Math.round(Math.max(860,Math.min(9000,length*125)));
    const cssH=(high-Math.floor(Math.min(54,...blobs.map(b=>b.center)))+4)*18;
    const dpr=Math.min(2,window?.devicePixelRatio||1);
    if(c.style){c.style.width=cssW+"px";c.style.height=cssH+"px";}
    c.width=Math.round(cssW*dpr);c.height=Math.round(cssH*dpr);
    ctx.setTransform?.(dpr,0,0,dpr,0,0);
    const x=ms=>52+(ms/1000-start)/length*(cssW-55),y=p=>18*(high-p)+9;
    const style=getComputedStyle(document?.documentElement);
    const col=k=>style.getPropertyValue("--"+k).trim();
    ctx.font="600 10.5px 'JetBrains Mono',Consolas,monospace";
    for(let i=0;i<cssH/18;i++) {
      const note=high-i;
      ctx.fillStyle=col([1,3,6,8,10].includes(note%12)?"bg-panel":"bg-input");ctx.fillRect(0,18*i,cssW,17);
      ctx.fillStyle=col("text-secondary");ctx.fillText(["C","C#","D","D#","E","F","F#","G","G#","A","A#","B"][note%12]+(Math.floor(note/12)-1),8,i*18+13);
    }
    ctx.font="600 12px 'Inter','PingFang SC','Microsoft YaHei UI',sans-serif";
    for(const b of blobs) {
      const dy=drag?.b===b?drag.shift:0;
      b.left=x(b.start_ms);b.right=x(b.end_ms);b.top=y(b.center+dy);
      ctx.fillStyle=col("aurora-cyan");ctx.globalAlpha=.42;ctx.fillRect(b.left,b.top-8,Math.max(4,b.right-b.left-1),16);ctx.globalAlpha=1;
      ctx.fillStyle=col("text-primary");ctx.fillText(b.text,b.left+2,b.top-10);
      ctx.strokeStyle=col("aurora-amber");ctx.lineWidth=1.5;ctx.beginPath();
      let open=false,prevMs=-1e9;
      for(const [ms,p] of b.curve) {
        if(Math.abs(p-b.center)>6) {open=false;continue;}
        if(!open||ms-prevMs>60) {ctx.moveTo(x(ms),y(p+dy));open=true;}
        else ctx.lineTo(x(ms),y(p+dy));
        prevMs=ms;
      }
      ctx.stroke();
    }
  }
  async function tune(all=false,one=null) {
    if(!measured) return;
    if(ui.getPendingSaveState?.()?.dirty) throw Error("请先保存并渲染当前编曲");
    const {p,id,revision}=measured;
    const body={revision,section:all?"":id,strength:Number(value("pitch-strength"))/100,...one};
    apply(await ui.apiRequest(base(p)+"/vocal-tune",{method:"POST",body}),p,id);
  }
  let phraseView=null, phraseRequest=null, phraseUrl="";
  const phraseStatus=text=>{if($("pitch-phrase-status")) $("pitch-phrase-status").textContent=text;};
  function releasePhrase() {
    phraseRequest?.abort(); phraseRequest=null;
    const audio=$("pitch-phrase-player");
    if(phraseUrl) {
      if(audio){audio.pause();audio.removeAttribute("src");audio.load();audio.hidden=true;}
      URL.revokeObjectURL(phraseUrl);phraseUrl="";
    }
    phraseStatus("");
  }
  function phraseReady(m) {
    const p=project(), bp=p?.blueprint, c=p?.render_manifests?.audio;
    return m && m===measured && !fxDirty() && !p?.isSandbox && !bp?.game_loop_mode
      && bp?.vocal_gender!=="instrumental" && bp?.sections?.some(s=>s.id===m.id&&!s.locked)
      && ["127.0.0.1","localhost","[::1]","::1"].includes(window.location?.hostname)
      && ["http:","https:"].includes(window.location?.protocol) && c?.engine_mode==="symbolic_whitebox"
      && c.dry_digest && (p.active_variant||"A")===c.active_variant && ui.state.activeTab==="pianoroll"
      && value("pitch-mode")==="pitch" && ui.state.activeSectionId===m.id
      && p.project_id===m.p.project_id && p.revision===m.revision && m.gen===c.generation_id;
  }
  const selectedBlob=()=>phraseView?.blobs.find(b=>String(b.id)===value("pitch-phrase-blob"));
  function resetPhraseTarget(){
    releasePhrase();
    const b=selectedBlob();
    $("pitch-phrase-target").value=b?String(Math.max(24,Math.min(100,Math.round(b.pitch??b.center)))):"";
  }
  function syncPhrase() {
    const panel=$("pitch-phrase");
    if(!panel) return;
    const next=phraseReady(measured)?measured:null;
    if(phraseView===next) return;
    releasePhrase(); phraseView=next;
    $("pitch-phrase-file").value="";
    const rows=(next?.blobs||[]).filter(b=>Number.isInteger(b.line)&&b.section===next.id)
      .map(b=>[String(b.id),"第 "+(b.line+1)+" 句 · "+b.text+" ("+Math.round(b.center)+")"]);
    panel.hidden=!rows.length;
    const pick=$("pitch-phrase-blob");options(pick,rows);pick.value=rows[0]?.[0]??"";
    resetPhraseTarget();
  }
  async function auditionPhrase(event,take) {
    if(!event.isTrusted) return;
    const panel=$("pitch-phrase"), m=phraseView, b=selectedBlob();
    if(!panel?.open || !b || !phraseReady(m) || fxWrite || capture)
      throw Error("请保存并渲染当前段落，选择带歌词的音块。");
    const revision=m.revision, section=m.id;
    let path, body, type;
    if(take) {
      body=$("pitch-phrase-file").files[0];
      if(!body?.size || body.size>16*1024**2) throw Error("请选择 16 MiB 内的本段录音。");
      path="/takes-preview?"+new URLSearchParams({revision,section,anchor:b.id,gate:value("live-gate"),
        auto:Boolean($("live-align")?.checked),offset:value("live-shift")});
      type="application/octet-stream";
    } else {
      const target=Number(value("pitch-phrase-target"));
      if(!Number.isInteger(target)||target<24||target>100) throw Error("请输入 24 至 100 的整数音高。");
      body=JSON.stringify({revision,section,blob:b.id,target,strength:Number(value("pitch-strength"))/100});
      path="/vocal-tune-preview";type="application/json";
    }
    stopMonitors();
    const request=new AbortController();phraseRequest=request;
    const current=()=>request===phraseRequest && panel.open && phraseReady(m) && b===selectedBlob();
    phraseStatus("正在本机生成单句干声…");
    try {
      const reply=await fetch(base(m.p)+path,{method:"POST",body,headers:{"Content-Type":type},
        cache:"no-store",mode:"same-origin",credentials:"same-origin",redirect:"error",signal:request.signal});
      if(!current()){await reply.body?.cancel();return;}
      const frames=Number(reply.headers.get("x-end-frame"))-Number(reply.headers.get("x-start-frame"));
      if(!reply.ok || reply.headers.get("x-revision")!==String(revision) || reply.headers.get("content-type")!=="audio/wav"
         || !Number.isInteger(frames) || frames<1 || frames>12*96000
         || Number(reply.headers.get("content-length"))!==44+frames*4) {
        await reply.body?.cancel();throw Error("当前音块或录音无法试听，请核对版本、音高与时长。");
      }
      const clip=await reply.blob();
      if(!current()) return;
      if(clip.size!==44+frames*4) throw Error("单句音频不完整。");
      const player=$("pitch-phrase-player");
      phraseUrl=URL.createObjectURL(clip);player.src=phraseUrl;player.hidden=false;
      phraseStatus((take?"补录":"修音")+" · 单句干声，未保存");
      try { await player.play(); } catch { if(current()) phraseStatus("点击播放试听 · 未保存"); }
    } catch(error) {
      if(current() && error.name!=="AbortError") phraseStatus(error.message);
    } finally {
      if(phraseRequest===request){phraseRequest=null;if(!panel.open||!phraseReady(m)) releasePhrase();}
    }
  }
  let fxView="", harmonyChoices=null, contextRead=null, fxWrite=null;
  const fxStatus=text=>{ if($("local-vocal-fx-status")) $("local-vocal-fx-status").textContent=text; };
  const fxDirty=()=>{
    const save=ui.getPendingSaveState?.();
    return !save || save.dirty || save.hasConflict || save.hasInFlight;
  };
  function fxPin() {
    if(!["127.0.0.1","localhost","[::1]","::1"].includes(window.location?.hostname)
       || !["http:","https:"].includes(window.location?.protocol)
       || ui.state.activeTab!=="pianoroll" || value("pitch-mode")!=="pitch") return null;
    const p=project(), c=p?.render_manifests?.audio, id=ui.state.activeSectionId, bp=p?.blueprint;
    if(!p?.project_id || p.isSandbox || !Number.isSafeInteger(p.revision) || p.revision<1
       || !bp?.sections?.some(s=>s.id===id) || bp.sections.some(s=>s.locked)
       || bp.game_loop_mode || bp.vocal_gender==="instrumental"
       || c?.engine_mode!=="symbolic_whitebox" || c.dry_owner_schema!==1
       || !c.dry_digest || !/^gen_\d{8}_\d{6}_[0-9a-f]{8}$/.test(c.generation_id)
       || c.active_variant!==(p.active_variant||"A")) return null;
    const tracks=bp.tracks_mix||[], solo=tracks.some(t=>t.solo);
    const active=tracks.filter(t=>solo?t.solo:!t.mute);
    const vocal=active.filter(t=>t.name==="vocal"&&t.role==="vocal").length===1;
    const wide=vocal&&active.filter(t=>t.name==="chords"&&t.role==="chords"&&t.vocal_pocket_duck>0).length===1;
    const harmony=vocal&&c.prefer_edge_tts===false
      && active.filter(t=>t.name==="harmony"&&t.role==="harmony").length===1;
    const key=JSON.stringify([p.project_id,p.revision,p.active_variant||"A",c.generation_id,id]);
    return {p,id,gen:c.generation_id,key,wide,harmony};
  }
  function clearHarmony() {
    contextRead?.controller.abort();
    contextRead=null;harmonyChoices=null;
    const pick=$("harmony-take");
    if(pick) { options(pick,[["","选择留存录音"]]); pick.value=""; }
  }
  function syncLocalFx() {
    const row=$("local-vocal-fx");
    if(!row) return;
    const pin=fxPin(), key=pin?.key||"";
    if(key!==fxView) {
      fxView=key;clearHarmony();fxStatus("");
    } else if((contextRead||harmonyChoices)&&fxDirty()) {
      clearHarmony();fxStatus("请先保存并渲染，再重新核对录音。");
    }
    row.hidden=!pin;
    $("wide-pocket-apply").disabled=!pin?.wide||Boolean(fxWrite);
    $("harmony-check").disabled=!pin?.harmony||Boolean(contextRead||fxWrite);
    $("harmony-take").disabled=!harmonyChoices?.takes.length||Boolean(fxWrite);
    $("harmony-apply").disabled=Boolean(fxWrite)||!pin?.harmony
      ||harmonyChoices?.key!==key||!harmonyChoices?.takes.some(t=>String(t.ordinal)===value("harmony-take"));
  }
  function stillFx(pin) { return fxPin()?.key===pin.key && !fxDirty(); }
  async function verifyHarmony(event) {
    if(!event.isTrusted || fxWrite || contextRead) return;
    const pin=fxPin();
    if(!pin?.harmony || !stillFx(pin)) throw Error("请先保存并渲染当前选中段落。");
    clearHarmony();
    const req={controller:new AbortController()};
    contextRead=req;syncLocalFx();
    fxStatus("正在核对本段留存录音…");
    try {
      const query=new URLSearchParams({revision:pin.p.revision,section_id:pin.id});
      const answer=await ui.apiRequest(base(pin.p)+"/retained-harmony-context?"+query,
        {cache:"no-store",credentials:"same-origin",signal:req.controller.signal});
      if(contextRead!==req || !stillFx(pin)) return;
      if(answer.revision!==pin.p.revision || answer.generation_id!==pin.gen || answer.section_id!==pin.id
         || !Number.isInteger(answer.note_midi) || answer.note_midi<40 || answer.note_midi>76
         || !Array.isArray(answer.takes) || answer.takes.length>3 || !answer.takes.every(
           (t,i)=>t?.ordinal===i+1 && typeof t.take_sha256==="string" && /^[0-9a-f]{64}$/.test(t.take_sha256)))
        throw Error("留存录音上下文已变，请重新核对。");
      harmonyChoices={key:pin.key,takes:answer.takes};
      options($("harmony-take"),[["","选择留存录音"],...answer.takes.map(t=>[String(t.ordinal),"Take "+t.ordinal])]);
      $("harmony-take").value="";
      fxStatus(answer.takes.length?"谱面音高 MIDI "+answer.note_midi+" · 提交时校验文件与音高。":"本段没有留存主唱录音。");
    } catch(error) {
      if(contextRead===req && stillFx(pin) && error.name!=="AbortError") {
        fxStatus("当前段落没有可用的和声录音。");
      }
    } finally {
      if(contextRead===req) contextRead=null;
      syncLocalFx();
    }
  }
  async function applyLocalFx(event, mode) {
    if(!event.isTrusted || fxWrite) return;
    const pin=fxPin(), isHarmony=mode==="harmony";
    if(!pin || !(isHarmony?pin.harmony:pin.wide) || !stillFx(pin))
      throw Error("请先保存并渲染当前工程。");
    const selectedTake=isHarmony&&harmonyChoices?.key===pin.key
      &&harmonyChoices.takes.find(t=>String(t.ordinal)===value("harmony-take"));
    if(isHarmony&&!selectedTake) throw Error("请先核对本段并选择一遍留存主唱。");
    const prompt=isHarmony
      ?"使用当前段落所选 Take "+selectedTake.ordinal+" 生成一枚谱面和声并重混母带？不改主唱或谱面。"
      :"对全曲现有和弦伴奏应用 1–3.5 kHz 人声避让并重混母带？本次不改变主唱干声。";
    if(!window.confirm(prompt)) { fxStatus("已取消，未提交。"); return; }
    if(!stillFx(pin) || isHarmony && (harmonyChoices?.key!==pin.key
       || String(selectedTake.ordinal)!==value("harmony-take"))) {
      syncLocalFx();throw Error("工程、段落或录音选择已变，请重新确认。");
    }
    const body={revision:pin.p.revision,confirm_apply:true};
    if(isHarmony){body.section_id=pin.id;body.take_sha256=selectedTake.take_sha256;}
    fxWrite=pin;syncLocalFx();fxStatus("正在本地校验并重混…");
    try {
      const res=await ui.apiRequest(base(pin.p)+(isHarmony?"/retained-harmony":"/wide-vocal-pocket"),
        {method:"POST",body,credentials:"same-origin"});
      if(!stillFx(pin) || res.project?.project_id!==pin.p.project_id
         || res.project?.revision!==pin.p.revision+1 || (res.project?.active_variant||"A")!==(pin.p.active_variant||"A")) {
        ui.showToast("音频已提交，已保留当前编辑或段落。请核对版本后刷新。","warn");
        return;
      }
      apply(res,pin.p,pin.id,false);
      const g5=res.qa_report?.gates?.G5_acoustic_clarity?.passed;
      fxStatus(g5===true?"已应用 · G5 通过":"已应用 · 请复核 G5");
    } catch(error) {
      if(stillFx(pin)) fxStatus("未提交 · "+error.message);
      throw error;
    } finally {
      fxWrite=null;syncLocalFx();
    }
  }
  let rows=[];
  function tracklist() {
    let n=0;
    $("ep-list")?.replaceChildren?.(...rows.map((row,i)=>{
      const el=document?.createElement?.("div"),label=document?.createElement?.("label"),check=document?.createElement?.("input");
      el.className="d-row";check.type="checkbox";check.checked=!!row.on;
      check.onchange=()=>{row.on=check.checked;tracklist();};
      label.append(check,(row.on?String(++n).padStart(2,"0")+" · ":"")+row.title+" · "+row.project_id.slice(-6));el.append(label);
      for(const d of [-1,1]) {
        const b=document?.createElement?.("button");b.textContent=d===1?"下移":"上移";b.className="btn-subtle";b.disabled=!rows[i+d];
        b.onclick=()=>{rows.splice(i,1);rows.splice(i+d,0,row);tracklist();};el.append(b);
      }
      return el;
    }));
    $("ep-build").disabled=n<2||n>12;
  }
  function download(url,name) {
    const a=document?.createElement?.("a");a.href=url;a.download=name;a.click();
  }
  function bind(controls) {
    ui=controls;
    on("dna-file","change",async e=>{
      cast=(await raw("/api/wish/import-character-dna",e.target.files[0])).characters;
      options($("dna-cast"),[["0","不使用角色"],...cast.map((c,i)=>[String(i+1),c.name])]);
      $("dna-cast").hidden=false;$("dna-cast").value="1";await character();
    });
    on("dna-cast","change",character);
    on("dna-image","change",async e=>{
      const file=e.target.files[0];
      if(file&&confirm("确认使用所选立绘作为新工程封面？")) {
        artwork=await image(file);$("dna-note").textContent="已选原画 · 新建歌曲时写入";
      }
    });
    on("live-track","change",takes);on("live-range","change",takes);
    on("live-start","click",record);
    on("live-file","change",e=>sendTake(e.target.files[0]));
    on("live-drop","dragover",e=>e.preventDefault());
    on("live-drop","drop",e=>{e.preventDefault();return sendTake(e.dataTransfer.files[0]);});
    on("live-voice","click",async()=>{
      if(ui.getPendingSaveState?.()?.dirty) throw Error("请先保存并渲染当前编曲");
      const {p}=target(),voice_id=value("voice-card"),remote=value("live-node")==="remote";
      if(!voice_id) throw Error("请先选择已授权音色卡");
      if(remote&&!confirm("将当前实录干声发送给配置的远程节点？该节点需有同一张授权音色卡。")) return;
      apply(await ui.apiRequest(base(p)+"/convert-recording",{method:"POST",body:{revision:p.revision,voice_id,remote}}),p,"");
    });
    on("pitch-mode","change",()=>{
      $("panel-pianoroll")?.classList?.toggle("tuning",value("pitch-mode")==="pitch");
      $("pitch-panel").hidden=value("pitch-mode")!=="pitch";sync();
    });
    on("pitch-phrase-blob","change",resetPhraseTarget);
    on("pitch-phrase-tune","click",e=>auditionPhrase(e,false));
    on("pitch-phrase-take","click",e=>auditionPhrase(e,true));
    on("pitch-phrase","toggle",()=>{if(!$("pitch-phrase").open)releasePhrase();});
    for(const control of ["pitch-phrase-target","pitch-strength","live-gate","live-shift","live-align"])
      on(control,"input",releasePhrase);
    on("pitch-phrase-file","change",releasePhrase);
    if($("pitch-phrase")) window.addEventListener?.("pagehide",releasePhrase);
    on("harmony-check","click",verifyHarmony);
    on("harmony-take","change",syncLocalFx);
    on("harmony-apply","click",e=>applyLocalFx(e,"harmony"));
    on("wide-pocket-apply","click",e=>applyLocalFx(e,"wide"));
    window.__museStore?.subscribe?.((_,reason)=>{
      if(["section","tab","project","conflict"].includes(reason)) syncPhrase();
      if($("local-vocal-fx")&&["section","tab","project","conflict"].includes(reason)) syncLocalFx();
    });
    if($("local-vocal-fx")) window.addEventListener?.("pagehide",clearHarmony);
    on("pitch-strength","input",()=>{$("pitch-pct").textContent=value("pitch-strength")+"%";});
    on("pitch-all","click",()=>tune(true));on("pitch-section","click",()=>tune());
    on("pitch-canvas","pointerdown",e=>{
      const b=measured?.blobs.find(b=>e.offsetX>=b.left&&e.offsetX<=b.right&&Math.abs(e.offsetY-b.top)<11);
      if(b) {drag={b,y:e.offsetY,shift:0};e.target.setPointerCapture(e.pointerId);}
    });
    on("pitch-canvas","pointermove",e=>{if(drag){drag.shift=Math.round((drag.y-e.offsetY)/18);plot();}});
    on("pitch-canvas","pointercancel",()=>{drag=null;plot();});
    on("pitch-canvas","pointerup",async()=>{
      if(!drag) return;
      const {b,shift}=drag;drag=null;plot();
      if(shift) await tune(false,{blob:b.id,target:Math.round(b.center+shift),strength:1});
    });
    on("open-album","click",async()=>{
      rows=(await ui.apiRequest("/api/projects")).projects.filter(p=>p.has_master_wav);
      tracklist();ui.openModal("modal-album");
    });
    on("ep-join","change",()=>{
      const gap=value("ep-join")==="gap",el=$("ep-seconds");
      el.min=gap ? .5 : 0;el.max=gap?4:6;el.value=Math.min(el.max,Math.max(el.min,el.value));
    });
    on("ep-build","click",async()=>{
      const ids=rows.filter(r=>r.on).map(r=>r.project_id),title=value("ep-title").trim();
      if(!title) throw Error("请填写专辑标题");
      const body={ids,title,producer:value("ep-by"),target:+value("ep-level"),natural:$("ep-natural").checked,[value("ep-join")]:+value("ep-seconds")};
      ui.closeModal("modal-album");
      const res=await ui.runJob(ids[0],"album",{method:"POST",body});download(res.url,"album.zip");
    });
  }
  window.MusePerformance={bind,sync,profile:()=>selected,attachCover,image,raw,download};
})();
