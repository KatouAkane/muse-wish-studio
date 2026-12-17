/* Frame positions, lyric fills and FFT windows all use master sample time. */
(() => {
  "use strict";
  const clean=s=>String(s||"").replace(/[\p{Extended_Pictographic}\p{Regional_Indicator}\u200d\ufe0f\u20e3]/gu,"");
  function lines(grid) {
    const rows=[];
    for(const word of grid.words) {
      const last=rows.at(-1),prev=last?.at(-1);
      if(!last||prev.section!==word.section||prev.line!==word.line||
         (word.line==null&&(last.length>=10||word.start_ms-prev.end_ms>350))) rows.push([]);
      rows.at(-1).push({...word,text:clean(word.text)+(word.lang==="en"?" ":"")});
    }
    return rows;
  }
  function spectrum(buffer,t) {
    const n=2048,re=new Float32Array(n),im=new Float32Array(n);
    const channel=buffer.getChannelData(0),pos=Math.floor(t*buffer.sampleRate);
    for(let i=0,j=0;i<n;i++) {
      re[j]=(channel[pos+i-n/2]||0)*(.5-.5*Math.cos(2*Math.PI*i/n));
      let bit=n>>1;
      while(j&bit) {j^=bit;bit>>=1;}j|=bit;
    }
    for(let step=1;step<n;step*=2) for(let k=0;k<step;k++) {
      const a=Math.cos(Math.PI*k/step),b=-Math.sin(Math.PI*k/step);
      for(let i=k;i<n;i+=2*step) {
        const j=i+step,r=re[j]*a-im[j]*b,h=im[j]*a+re[j]*b;
        re[j]=re[i]-r;im[j]=im[i]-h;re[i]+=r;im[i]+=h;
      }
    }
    return Array.from({length:84},(_,i)=>{
      const k=Math.round(2*300**(i/84));
      return Math.min(1,Math.log1p(Math.hypot(re[k],im[k]))/5);
    });
  }
  function draw(ctx,model,frame,look,reading) {
    const {grid,buffer,cover,rows,color}=model,t=frame/60,ms=t*1000,vertical=look==="portrait";
    const w=vertical?1080:1920,h=vertical?1920:1080;
    ctx.save();ctx.scale(ctx.canvas.width/w,ctx.canvas.height/h);
    function circle(x,y,r,fill,stroke,width=1) {
      ctx.beginPath();ctx.arc(x,y,r,0,2*Math.PI);
      if(fill){ctx.fillStyle=fill;ctx.fill();}
      if(stroke){ctx.strokeStyle=stroke;ctx.lineWidth=width;ctx.stroke();}
    }
    function label(s,x,y,size,fill="#f2efe9",align="center",width=w*.85) {
      ctx.fillStyle=fill;ctx.textAlign=align;ctx.font="500 "+size+"px 'Microsoft YaHei UI','Yu Gothic',sans-serif";
      ctx.fillText(clean(s),x,y,width);
    }
    const phase=t*grid.bpm/60,pulse=Math.exp(-5*(phase%1));
    ctx.fillStyle="#10171c";ctx.fillRect(0,0,w,h);
    const glow=ctx.createRadialGradient(.32*w+140*Math.sin(t*.4),.42*h,0,w/2,h/2,h);
    glow.addColorStop(0,color);glow.addColorStop(1,"#0d1019");
    ctx.globalAlpha=.74;ctx.fillStyle=glow;ctx.fillRect(0,0,w,h);ctx.globalAlpha=1;
    if(look==="art"&&cover) {
      const ratio=Math.max(w/cover.width,h/cover.height)*(1.06-.05*Math.cos(t*.32));
      ctx.drawImage(cover,(w-cover.width*ratio)/2+8*Math.sin(t*.2),(h-cover.height*ratio)/2,cover.width*ratio,cover.height*ratio);
      const shade=ctx.createRadialGradient(w/2,h*.4,150,w/2,h/2,1100);
      shade.addColorStop(0,"#0000");shade.addColorStop(1,"#000b");ctx.fillStyle=shade;ctx.fillRect(0,0,w,h);
      ctx.fillStyle="#080b12bd";ctx.fillRect(0,705,w,375);
    }
    if(look==="vinyl") {
      ctx.save();ctx.translate(456,506);ctx.rotate(t*1.5);
      circle(0,0,345,"#080b10","#8c9093",3);
      for(let i=137;i<338;i+=4) circle(0,0,i,null,i%3?"#22272d":"#373f42",1.6);
      const gloss=ctx.createLinearGradient(-168,-215,165,204);
      ["#fff0","#d4e5ed22","#fff0","#fff1","#fff0"].forEach((c,i)=>gloss.addColorStop(i/4,c));
      circle(0,0,341,gloss);circle(0,0,128,color,"#f5e3be",3);
      if(cover) {ctx.save();ctx.clip();ctx.drawImage(cover,-128,-128,256,256);ctx.restore();}
      else label("MUSEWISH",0,-48,23);
      circle(0,0,15,"#0b0f13","#e3d8bd",5);ctx.restore();
      circle(819,195,35,"#20272b","#8c9392",7);
      ctx.strokeStyle="#d8d0c3";ctx.lineWidth=12;ctx.beginPath();ctx.moveTo(819,195);ctx.lineTo(779,470);ctx.lineTo(716,549);ctx.stroke();
      ctx.save();ctx.translate(716,549);ctx.rotate(.69);ctx.fillStyle="#dcb578";ctx.fillRect(-17,-15,34,69);ctx.restore();
    } else if(vertical) {
      circle(540,580,301+pulse*17,null,"#e2f0e880",3);
      circle(540,580,278,"#11192355","#e5dfc8",2);
      if(cover) {ctx.save();ctx.clip();ctx.drawImage(cover,262,302,556,556);ctx.restore();}
      else label("MUSEWISH",540,594,45);
    }
    const bar=grid.bars.findLast(b=>b.ms<=ms);
    const meta=grid.key+"  /  "+grid.bpm+" BPM"+(bar?.chord?"   "+bar.chord:"");
    if(vertical) {
      label(grid.title,w/2,108,48,"#fff","center",w*.86);
      label(meta,w/2,162,32,"#d9e4e4","center",w*.86);
    } else {
      label(grid.title,72,96,43,"#fff","left",w*.52);
      label(meta,w-72,96,28,"#eef0f0","right",w*.34);
    }
    const x=look==="vinyl"?1350:w/2,y=vertical?1150:look==="art"?855:510;
    const i=rows.findIndex(row=>row.at(-1).end_ms>=ms);
    if(i!==-1) {
      const row=rows[i],s=row.map(a=>a.text).join(""),next=rows[i+1]?.map(a=>a.text).join("");
      const max=look==="vinyl"?920:w*.88;
      const size=(vertical?86:70)*(vertical?1+.018*Math.sin(t*2):1);
      label(s,x,y,size,"#b8bdc5","center",max);
      const full=ctx.measureText(s).width,width=Math.min(max,full);
      let lit=0;
      for(const a of row) lit+=ctx.measureText(a.text).width*Math.min(1,Math.max(0,(ms-a.start_ms)/Math.max(1,a.end_ms-a.start_ms)));
      ctx.save();ctx.beginPath();ctx.rect(x-width/2,y-size*1.2,lit*width/Math.max(1,full),size*1.55);ctx.clip();
      label(s,x,y,size,"#ffe1a0","center",max);ctx.restore();
      if(reading) label(row.map(a=>a.reading).join(" "),x,y-(vertical?124:95),vertical?38:30,"#f4deb7","center",max);
      if(next) label(next,x,y+(vertical?108:90),vertical?44:38,"#c3cbd1","center",max);
    }
    const spectrumNow=spectrum(buffer,t),before=spectrum(buffer,Math.max(0,t-.025));
    ctx.fillStyle="#93d9d1";
    spectrumNow.forEach((a,i)=>{
      const v=3+(a*.6+before[i]*.4)*(look==="art"?74:144),step=w/190;
      for(const side of [-1,1])ctx.fillRect(w/2+side*(i+.5)*step-step*.31,h-33-v,step*.62,v);
    });
    ctx.restore();
  }
  function bindFfmpegWizard(ui) {
    const $=ui.byId,panel=$("mw-ffmpeg"),field=$("mw-ffmpeg-path"),result=$("mw-ffmpeg-result");
    const inspect=$("mw-ffmpeg-inspect"),test=$("mw-ffmpeg-test"),reset=$("mw-ffmpeg-reset");
    if(!panel||!field||!result||!inspect||!test||!reset) return;
    const endpoint="/api/engines/providers";
    let review=null,busy=false,version=0;
    const supported=["h264_nvenc","libx264"];
    const labels={passed:"通过",timeout:"超时",unavailable:"不可用"};
    const refreshButtons=()=>{
      inspect.disabled=busy||!field.value.trim();
      test.disabled=busy||review?.path!==field.value.trim();
      reset.disabled=busy;
    };
    async function refreshStatus() {
      const stamp=++version;
      try {
        const data=await ui.apiRequest(endpoint);
        if(stamp!==version||panel.open!==true) return;
        const cfg=data?.ffmpeg;
        const valid=supported.filter(codec=>cfg?.codecs?.includes(codec));
        result.textContent=cfg?.source==="local" ? "已保存自定义 FFmpeg"+(valid.length?" · 已通过："+valid.join("、"):"") :
          "未配置自定义 FFmpeg，导出使用本机 PATH。";
      } catch {
        if(stamp===version&&panel.open) result.textContent="无法读取本机 FFmpeg 配置。";
      }
    }
    async function action(kind) {
      if(busy) return;
      const path=field.value.trim(),body={action:kind};
      if(kind!=="reset") {
        if(!path) return;
        body.path=path;
      }
      if(kind==="test_save") {
        if(review?.path!==path) return;
        body.sha256=review.sha256;
      }
      const stamp=++version;
      busy=true;
      review=null;
      refreshButtons();
      result.textContent=kind==="test_save"?"正在分别试编码 h264_nvenc 和 libx264…":"正在处理本机设置…";
      try {
        const data=await ui.apiRequest(endpoint,{method:"POST",body:{ffmpeg_wizard:body}});
        if(stamp!==version) return;
        if(kind==="inspect"&&typeof data?.sha256==="string"&&/^[a-f0-9]{64}$/.test(data.sha256)) {
          review={path,sha256:data.sha256};
          result.textContent="文件 SHA-256："+data.sha256+"。请仅在信任该文件时继续。";
        } else if(kind==="test_save") {
          result.textContent=supported.map(codec=>codec+"："+(labels[data?.codecs?.[codec]]||"不可用")).join("；")+
            (data?.saved?"。已保存本机设置。":"。未保存，原配置不变。");
        } else if(kind==="reset"&&data?.saved) {
          field.value="";
          result.textContent="已恢复使用本机 PATH。";
        } else {
          result.textContent="无法验证本机 FFmpeg 文件。";
        }
      } catch {
        if(stamp===version) result.textContent="操作失败。请检查本机 FFmpeg 路径、文件是否已更新和配置目录权限。";
      } finally {
        busy=false;
        refreshButtons();
      }
    }
    panel.addEventListener("toggle",()=>{if(panel.open&&!busy&&!review) refreshStatus();});
    field.addEventListener("input",()=>{
      version++;
      review=null;
      result.textContent="";
      refreshButtons();
    });
    inspect.addEventListener("click",()=>action("inspect"));
    test.addEventListener("click",()=>action("test_save"));
    reset.addEventListener("click",()=>action("reset"));
    refreshButtons();
  }
  function bind(ui) {
    bindFfmpegWizard(ui);
    const $=ui.byId,canvas=$("mv-canvas"),audio=$("mv-audio");
    if(!canvas?.getContext||!audio?.addEventListener) return;
    let model,context,cancel,raf,session=0;
    const util=window.MusePerformance;
    const status=s=>{if($("mv-status")) $("mv-status").textContent=s;};
    const on=(id,event,fn)=>$(id)?.addEventListener?.(event,async e=>{
      try {await fn(e);} catch(err){status(err.message);ui.showToast(err.message,"warn");}
    });
    const settings=()=>({template:$("mv-look")?.value,readings:$("mv-reading")?.checked,uhd:$("mv-uhd")?.checked});
    function paint(t) {
      if(!model) return;
      const {template,readings,uhd}=settings(),v=template==="portrait";
      const w=v?1080:uhd?3840:1920,h=v?1920:uhd?2160:1080;
      if(canvas.width!==w||canvas.height!==h) {canvas.width=w;canvas.height=h;}
      draw(canvas.getContext("2d"),model,Math.floor(t*60),template,readings);
    }
    function preview() {
      cancelAnimationFrame(raf);if(!model||cancel) return;
      if($("modal-mv")?.hidden) {audio.pause();return;}
      paint(audio.currentTime);
      if(!audio.paused) raf=requestAnimationFrame(preview);
    }
    async function cover(blob) {
      model.cover=await createImageBitmap(blob);
      const tile=document?.createElement?.("canvas");tile.width=tile.height=1;
      const c=tile.getContext("2d");c.drawImage(model.cover,0,0,1,1);
      model.color="rgb("+Array.from(c.getImageData(0,0,1,1).data.slice(0,3)).join(",")+")";
    }
    on("open-mv","click",async()=>{
      const id=++session,p=ui.state.currentProject,path="/api/projects/"+encodeURIComponent(p.project_id);
      ui.stopPlayback();audio.pause();model=null;
      context??=new AudioContext();await context.resume();
      const meta=await ui.apiRequest(path+"/mv");
      const src=ui.state.artifactUrls.master_wav;
      const buffer=await context.decodeAudioData(await (await fetch(src)).arrayBuffer());
      if(id!==session) return;
      model={...meta,p,path,buffer,rows:lines(meta.grid),color:p.blueprint.provenance?.character_profile?.colors?.[0]||"#325861"};
      if(meta.cover) await cover(await (await fetch(path+"/files/cover_art.png",{cache:"no-store"})).blob());
      $("mv-fast").disabled=!meta.ffmpeg;
      status(meta.ffmpeg?"可用本机编码":"浏览器实时录制 · 请保持前台");
      audio.src=src;ui.openModal("modal-mv");paint(0);
    });
    on("mv-cover","change",async e=>{
      const data=await util.image(e.target.files[0]);
      await util.raw(model.path+"/cover",data);await cover(data);preview();
    });
    for(const id of ["mv-look","mv-reading","mv-uhd"]) on(id,"change",preview);
    for(const event of ["play","seeked"]) on("mv-audio",event,preview);
    on("mv-fast","click",async()=>{
      audio.pause();ui.closeModal("modal-mv");
      const res=await ui.runJob(model.p.project_id,"mv",{method:"POST",body:{revision:model.p.revision,...settings()}});
      util.download(res.url,"MuseWish.mp4");
    });
    on("mv-native","click",async()=>{
      if(cancel){cancel();return;}
      if(!window.MediaRecorder||!canvas.captureStream) throw Error("当前浏览器不支持视频录制");
      if(settings().template==="art"&&!model.cover) throw Error("请先上传封面");
      const mime=["video/mp4;codecs=avc1,mp4a.40.2","video/mp4;codecs=avc1.42E01E,mp4a.40.2",
        "video/webm;codecs=vp9,opus","video/webm"].find(m=>MediaRecorder.isTypeSupported(m));
      if(!mime) throw Error("当前浏览器没有可用编码器");
      await context.resume();audio.pause();paint(0);
      const stream=canvas.captureStream(60),bus=context.createMediaStreamDestination(),src=context.createBufferSource();
      src.buffer=model.buffer;src.connect(bus);stream.addTrack(bus.stream.getAudioTracks()[0]);
      const chunks=[],btn=$("mv-native");
      let aborted=false,handle;
      try {
        const recorder=new MediaRecorder(stream,{mimeType:mime,videoBitsPerSecond:canvas.width===3840?40000000:14000000});
        for(const id of ["mv-look","mv-reading","mv-cover","mv-fast","mv-uhd"]) $(id).disabled=true;
        audio.hidden=true;btn.textContent="取消录制";
        await new Promise((resolve,reject)=>{
          recorder.ondataavailable=e=>{if(e.data.size) chunks.push(e.data);};
          recorder.onstop=resolve;recorder.onerror=()=>reject(Error("浏览器编码失败"));
          const stop=()=>{if(recorder.state!=="inactive") recorder.stop();};
          cancel=()=>{aborted=true;stop();};src.onended=stop;
          recorder.start(1000);const start=context.currentTime;src.start(start);
          function loop(){
            if($("modal-mv")?.hidden||document?.hidden){cancel?.();return;}
            const time=context.currentTime-start;
            paint(time);status(Math.min(100,Math.floor(time/model.buffer.duration*100))+"%");
            handle=requestAnimationFrame(loop);
          }
          loop();
        });
        if(!aborted&&chunks.length) {
          const url=URL.createObjectURL(new Blob(chunks,{type:mime}));
          util.download(url,"MuseWish."+(mime.includes("mp4")?"mp4":"webm"));setTimeout(()=>URL.revokeObjectURL(url),60000);
          status("已生成视频");
        } else status("录制已取消");
      } finally {
        cancelAnimationFrame(handle);cancel=null;src.stop();src.disconnect();stream.getTracks().forEach(t=>t.stop());
        for(const id of ["mv-look","mv-reading","mv-cover","mv-uhd"]) $(id).disabled=false;
        $("mv-fast").disabled=!model.ffmpeg;audio.hidden=false;btn.textContent="浏览器导出 · 60 fps";preview();
      }
    });
  }
  window.MuseMV={bind,draw,lines,clean,spectrum};
})();
