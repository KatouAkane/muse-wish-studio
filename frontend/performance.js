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
    if(!ui || !p?.blueprint || !$("live-track")?.replaceChildren || typeof Option==="undefined") return;
    const k=p.project_id+":"+p.revision;
    if(signature!==k) {
      signature=k;
      options($("live-track"),p.blueprint.tracks_mix.map(t=>[t.name,t.name==="vocal"?"主唱 · vocal":t.name]));
      options($("live-range"),[["","全曲跟录"],...p.blueprint.sections.map(s=>[s.id,s.id+" · "+s.label])]);
      takes();
    }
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
    ui.stopPlayback();
    for(const id of ["live-player","pitch-player","mv-audio"]) $(id)?.pause?.();
  }
  function apply(res,p,section) {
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
      audio.play?.()?.catch?.(()=>{});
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
  async function loadPitch() {
    if(!project()?.blueprint || !$("pitch-canvas")?.getContext) return;
    const p=project(),cred=p.render_manifests?.audio;
    if(!cred?.dry_digest || cred.active_variant!==(p.active_variant||"A")) {
      pitchKey="";measured=null;
      if($("pitch-note")) $("pitch-note").textContent="请先渲染当前工程";
      $("pitch-canvas").width=1;
      return;
    }
    const id=ui.state.activeSectionId,key=p.project_id+":"+p.revision+":"+id;
    if(key===pitchKey) return;
    pitchKey=key;
    measured=null;
    $("pitch-note").textContent="测量 F0…";
    $("pitch-canvas").width=1;
    try {
      const data=await ui.apiRequest(base(p)+"/vocal-pitch?section="+encodeURIComponent(id));
      if(key!==pitchKey) return;
      measured={...data, ...timing(p.blueprint,id),id,p};
      $("pitch-note").textContent=data.blobs.length?"拖动音块移调 · 细线为实测 F0":"该段未测到人声";
      $("pitch-player").src=ui.state.artifactUrls.master_wav;
      $("pitch-player").currentTime=measured.start;
      plot();
      const viewport=$("pitch-canvas")?.parentElement;
      if(viewport&&data.blobs.length) viewport.scrollTop=data.blobs.reduce((a,b)=>a+b.top,0)/data.blobs.length-viewport.clientHeight/2;
    } catch(e) { pitchKey="";$("pitch-note").textContent="请先渲染当前工程";throw e; }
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
