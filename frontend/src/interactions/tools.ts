import type { StudioRuntime } from '../runtime.js';
import type { InteractionPorts, RollMetrics } from './ports.js';
import type { Section, StudioRequest, WireRecord } from '../types.js';

export function installTools(scope: StudioRuntime): Pick<InteractionPorts, "runJob" | "optionsFor" | "chordColors" | "editToken" | "editFx" | "drawVelocity" | "setupStudioTools"> {
  const { global, state, synth, PIANO_KEY_W } = scope;
  const {document} = global;
  const {byId} = scope;
  const escapeHtml = (...args: Parameters<StudioRuntime["escapeHtml"]>) => scope.escapeHtml(...args);
  const t = (...args: Parameters<StudioRuntime["t"]>) => scope.t(...args);
  const getBlueprint = (...args: Parameters<StudioRuntime["getBlueprint"]>) => scope.getBlueprint(...args);
  const getActiveSection = (...args: Parameters<StudioRuntime["getActiveSection"]>) => scope.getActiveSection(...args);
  const showToast = (...args: Parameters<StudioRuntime["showToast"]>) => scope.showToast(...args);
  const apiRequest = (...args: Parameters<StudioRuntime["apiRequest"]>) => scope.apiRequest(...args);
  const ensurePersistedProject = (...args: Parameters<StudioRuntime["ensurePersistedProject"]>) => scope.ensurePersistedProject(...args);
  const flushBlueprintSave = (...args: Parameters<StudioRuntime["flushBlueprintSave"]>) => scope.flushBlueprintSave(...args);
  const ensureSavedBeforeAction = (...args: Parameters<StudioRuntime["ensureSavedBeforeAction"]>) => scope.ensureSavedBeforeAction(...args);
  const scheduleBlueprintSave = (...args: Parameters<StudioRuntime["scheduleBlueprintSave"]>) => scope.scheduleBlueprintSave(...args);
  const applyProjectResponse = (...args: Parameters<StudioRuntime["applyProjectResponse"]>) => scope.applyProjectResponse(...args);
  const refreshProjectsList = (...args: Parameters<StudioRuntime["refreshProjectsList"]>) => scope.refreshProjectsList(...args);
  const selectProject = (...args: Parameters<StudioRuntime["selectProject"]>) => scope.selectProject(...args);
  const toggleWishDock = (...args: Parameters<StudioRuntime["toggleWishDock"]>) => scope.toggleWishDock(...args);
  const undoLastCopilotEdit = (...args: Parameters<StudioRuntime["undoLastCopilotEdit"]>) => scope.undoLastCopilotEdit(...args);
  const runProsodyFix = (...args: Parameters<StudioRuntime["runProsodyFix"]>) => scope.runProsodyFix(...args);
  const renderAudio = (...args: Parameters<StudioRuntime["renderAudio"]>) => scope.renderAudio(...args);
  const startPlayback = (...args: Parameters<StudioRuntime["startPlayback"]>) => scope.startPlayback(...args);
  const compareMix = (...args: Parameters<StudioRuntime["compareMix"]>) => scope.compareMix(...args);
  const stopPlayback = (...args: Parameters<StudioRuntime["stopPlayback"]>) => scope.stopPlayback(...args);
  const rollTrackName = (...args: Parameters<StudioRuntime["rollTrackName"]>) => scope.rollTrackName(...args);
  const getRollMetrics = (...args: Parameters<StudioRuntime["getRollMetrics"]>) => scope.getRollMetrics(...args);
  const drawPianoRoll = (...args: Parameters<StudioRuntime["drawPianoRoll"]>) => scope.drawPianoRoll(...args);
  const renderStructureTab = (...args: Parameters<StudioRuntime["renderStructureTab"]>) => scope.renderStructureTab(...args);
  const renderLyricsTab = (...args: Parameters<StudioRuntime["renderLyricsTab"]>) => scope.renderLyricsTab(...args);
  const renderPianoRollTab = (...args: Parameters<StudioRuntime["renderPianoRollTab"]>) => scope.renderPianoRollTab(...args);
  const renderDrumMatrix = (...args: Parameters<StudioRuntime["renderDrumMatrix"]>) => scope.renderDrumMatrix(...args);
  const renderPreviewTab = (...args: Parameters<StudioRuntime["renderPreviewTab"]>) => scope.renderPreviewTab(...args);
  const renderMixerDock = (...args: Parameters<StudioRuntime["renderMixerDock"]>) => scope.renderMixerDock(...args);
  const updateMixTrack = (...args: Parameters<StudioRuntime["updateMixTrack"]>) => scope.updateMixTrack(...args);
  const closeModal = (...args: Parameters<StudioRuntime["closeModal"]>) => scope.closeModal(...args);
  const preference = (...args: Parameters<StudioRuntime["preference"]>) => scope.preference(...args);
  const narrow = (...args: Parameters<StudioRuntime["narrow"]>) => scope.narrow(...args);
  const setupPanels = (...args: Parameters<StudioRuntime["setupPanels"]>) => scope.setupPanels(...args);
  const barLength = (...args: Parameters<StudioRuntime["barLength"]>) => scope.barLength(...args);
  const paintSeek = (...args: Parameters<StudioRuntime["paintSeek"]>) => scope.paintSeek(...args);
  const seek = (...args: Parameters<StudioRuntime["seek"]>) => scope.seek(...args);

  async function runJob(pid: string, action: string, request?: StudioRequest): Promise<WireRecord> {
    const base = "/api/projects/" + encodeURIComponent(pid);
    if (typeof global.EventSource !== "function") return apiRequest(base + "/" + action, request);
    if (state.jobPending) throw new Error("已有任务进行中");
    state.jobPending = true;
    const panel = byId("job-panel");
    const cancel = byId("cancel-job");
    let stream, poll;
    try {
      const job = await apiRequest(base + "/jobs/" + action, request);
      const path = "/api/jobs/" + encodeURIComponent(job.job_id);
      if (panel) panel.hidden = false;
      if (cancel) {
        cancel.disabled = false;
        cancel.onclick = async () => {
          cancel.disabled = true;
          try { await apiRequest(path + "/cancel", { method: "POST" }); }
          catch (e) { showToast(e.message, "warn"); cancel.disabled = false; }
        };
      }
      return await new Promise<WireRecord>((resolve, reject) => {
        function update(data) {
          const stage = byId("job-stage");
          if (stage) stage.textContent = data.stage + " · " + Math.round(data.progress*100) + "%";
          const progress = byId("job-progress");
          if (progress) progress.value = data.progress;
          if (data.status === "succeeded") resolve(data.result);
          else if (data.status === "cancelled") reject(new Error("任务已取消"));
          else if (data.status === "failed") reject(Object.assign(new Error(data.error), {status:data.status_code}));
          else return false;
          return true;
        }
        if (update(job)) return;
        stream = new global.EventSource(path + "/events");
        stream.onmessage = e => { try { update(JSON.parse(e.data)); } catch (err) { reject(err); } };
        stream.onerror = () => {
          stream.close();
          const check = async () => {
            try { if (!update(await apiRequest(path))) poll = global.setTimeout(check, 800); }
            catch (e) { reject(e); }
          };
          check();
        };
      });
    } finally {
      stream?.close();
      if (poll) global.clearTimeout(poll);
      if (panel) panel.hidden = true;
      if (cancel) cancel.onclick = null;
      state.jobPending = false;
    }
  }
  async function manageProject(clone: boolean) {
    if (state.busy || !await ensureSavedBeforeAction("工程管理")) return;
    const title = clone ? null : global.prompt("歌曲标题", getBlueprint()?.title)?.trim();
    if (!clone && !title) return;
    try {
      const pid = await ensurePersistedProject();
      const res = await apiRequest("/api/projects/" + encodeURIComponent(pid) + (clone ? "/duplicate" : "/meta"), {
        method: clone ? "POST" : "PATCH",
        body: {expected_revision: state.currentProject?.revision, ...(clone ? {} : {title})}
      });
      if (pid !== state.currentProject?.project_id) return;
      ++scope._viewGen;
      stopPlayback();
      applyProjectResponse(res, clone);
      await refreshProjectsList();
    } catch (e) { showToast(e.message, "warn"); }
  }

  function optionsFor(labels: Record<string, string>, current: string) {
    return Object.entries(labels).map(([value,label])=>
      `<option value="${value}" ${value===current?"selected":""}>${label}</option>`).join("");
  }

  async function chordColors(sec: WireRecord, i: number) {
    const bp=getBlueprint(),box=byId("color-palette");
    if(!box)return;
    const symbols=sec.chords.map(c=>c.symbol);
    const query=new URLSearchParams({symbol:symbols[i],before:symbols[i-1]||"",after:symbols[i+1]||"",key:bp.key_root});
    const {colors}=await apiRequest("/api/chords/colors?"+query);
    if(getBlueprint()!==bp)return;
    box.innerHTML='<form method="dialog"><strong>和弦色彩 · '+escapeHtml(symbols[i])+
      '</strong><div class="color-options">'+colors.map((c,j)=>'<button type="button" data-color="'+j+'">'+escapeHtml(c.symbol)+'</button>').join("")+
      '</div><div class="detail-actions"><button class="btn-subtle">取消</button><button type="button" class="btn-aurora" data-apply disabled>应用和弦</button></div></form>';
    const apply=box?.querySelector?.<HTMLButtonElement>("[data-apply]");
    let selected;
    box?.querySelectorAll?.<HTMLElement>("[data-color]")?.forEach(btn=>btn?.addEventListener?.("click",()=>{
      selected=colors[Number(btn?.dataset?.color)];
      box?.querySelectorAll?.<HTMLElement>("[data-color]")?.forEach(b=>b?.setAttribute?.("aria-pressed",String(b===btn)));
      synth.previewChord(selected.midi_voicing,selected.symbol);
      if(apply&&!sec.locked)apply.disabled=false;
    }));
    apply?.addEventListener?.("click",()=>{
      if(!selected||sec.locked||bp!==getBlueprint())return;
      const ch=sec.chords[i], old=ch.midi_voicing;
      for(const n of sec.arp_notes||[])if(n.beat>=ch.beat && n.beat<ch.beat+barLength()){
        const index=old.findIndex(p=>p%12===n.pitch%12);
        if(index>=0)n.pitch+=selected.midi_voicing[index%4]-old[index];
      }
      for(const n of sec.bass_notes||[])if(n.beat>=ch.beat && n.beat<ch.beat+barLength()){
        n.pitch+=((selected.root-n.pitch%12+18)%12)-6;
      }
      ch.symbol=selected.symbol;ch.midi_voicing=selected.midi_voicing;
      box?.close?.();
      synth.setBlueprint(bp);
      scheduleBlueprintSave({sections:bp.sections});
      void flushBlueprintSave();
      renderStructureTab();renderPreviewTab();
    });
    box?.showModal?.();
  }

  function tokenLocation(sec: WireRecord,tok: WireRecord) {
    let index=0;
    for(const [lineIndex,line] of (sec.lyrics_lines||[]).entries()){
      let cursor=0;
      while(index<sec.lyric_tokens.length){
        const t=sec.lyric_tokens[index],at=line.indexOf(t.text,cursor);
        if(at<0)break;
        cursor=at+t.text.length;
        if(t===tok){
          let left=at,right=cursor;
          if(t.lang==="en"){
            while(left>0&&/[a-z']/i.test(line[left-1]))left--;
            while(right<line.length&&/[a-z']/i.test(line[right]))right++;
          }
          return {lineIndex,line,left,right,index};
        }
        index++;
      }
    }
  }
  async function showRhymes(sec: Section,tok: WireRecord,target: Element | null | undefined) {
    const where=tokenLocation(sec,tok);
    if(!where||!target)return;
    const {lineIndex,line,left,right,index}=where, word=line.slice(left,right);
    const prev=sec.lyric_tokens[index-1],next=sec.lyric_tokens[index+1];
    const query=new URLSearchParams({word,lang:tok.lang,pitch:tok.midi_pitch,
      prev_pitch:prev?.midi_pitch||0,next_pitch:next?.midi_pitch||0,
      prev_tone:prev?.tone_or_stress||0,next_tone:next?.tone_or_stress||0} as unknown as Record<string, string>);
    const data=await apiRequest("/api/prosody/rhymes?"+query);
    target.innerHTML=data.candidates.map(w=>'<button type="button">'+escapeHtml(w)+'</button>').join("")||"词库暂无匹配";
    target?.querySelectorAll?.("button")?.forEach(btn=>btn?.addEventListener?.("click",async()=>{
      if(sec.locked||!getBlueprint()?.sections?.includes(sec))return;
      const lines=sec.lyrics_lines.slice();
      lines[lineIndex]=line.slice(0,left)+btn?.textContent+line.slice(right);
      byId("performance-editor")?.close?.();
      await runProsodyFix(sec.id,true,lines,{rhyme:true});
      renderLyricsTab();renderPreviewTab();
    }));
  }
  async function loadPacks(){
    const box=byId("pack-list");
    if(!box)return;
    const {packs}=await apiRequest("/api/samples/packs");
    box.innerHTML=packs.map((p,i)=>'<article><div>'+escapeHtml(p.label)+' · '+(p.builtin?"内置":"外部")+
      ' · '+escapeHtml(p.license)+' <small>'+p.regions+' 区 · '+(p.bytes/1048576).toFixed(2)+' MB · SHA-256 '+escapeHtml(p.sha256.slice(0,12))+
      ' · '+escapeHtml(p.instruments.join(" / "))+'</small></div><button class="btn-subtle btn-xs" data-pack="'+i+'">试听 '+(p.name==="drums"?"鼓点":"C4")+'</button></article>').join("");
    box?.querySelectorAll?.<HTMLElement>("[data-pack]")?.forEach(btn=>btn?.addEventListener?.("click",()=>{
      const p=packs[Number(btn?.dataset?.pack)];
      const player=new Audio("/api/samples/preview?"+new URLSearchParams({name:p.name,builtin:p.builtin} as Record<string, string>));
      player.play().catch(()=>showToast("采样不可播放","warn"));
    }));
  }
  async function loadLoras(){
    const bp=getBlueprint(),picker=byId("lora-id"),level=byId("lora-strength");
    if(!picker||!level)return;
    const data=await apiRequest("/api/engines/loras");
    picker.innerHTML='<option value="">无 LoRA</option>'+data.loras.map(w=>'<option>'+escapeHtml(w)+'</option>').join("");
    picker.value=bp?.lora_id||"";
    level.value=String(bp?.lora_strength??.65);
    const out=byId("lora-level"),err=byId("lora-warnings");
    if(out)out.textContent=level.value;
    if(err)err.textContent=data.rejected.map(r=>r.file+" · "+r.error).join(" / ");
  }
  function bindPacks(){
    for(const [id,load] of [["sample-center",loadPacks],["ace-loras",loadLoras]] as const){
      byId(id)?.addEventListener?.("toggle",e=>{if((e.target as HTMLDetailsElement)?.open)load().catch(err=>showToast(err.message,"warn"));});
    }
    byId("lora-strength")?.addEventListener?.("input",e=>{
      const out=byId("lora-level");if(out)out.textContent=(e.target as HTMLInputElement)?.value;
    });
    for(const id of ["lora-id","lora-strength"])byId(id)?.addEventListener?.("change",()=>{
      const bp=getBlueprint();if(!bp)return;
      const patch={lora_id:byId("lora-id")?.value||"",lora_strength:Number(byId("lora-strength")?.value??.65)};
      Object.assign(bp,patch);scheduleBlueprintSave(patch);
    });
  }

  function editToken(tok: WireRecord) {
    const box=byId("performance-editor");
    if(!box) return;
    box.innerHTML=`<form method="dialog"><strong>演唱 · ${escapeHtml(tok.text)}</strong><div class="color-options" data-rhymes></div>
      <label>自定义注音<input name="phonetic_override" maxlength="64" value="${escapeHtml(tok.phonetic_override||"")}"></label>
      <label>唱法<select name="technique">${optionsFor({natural:"自然",airy:"气声",chest_belt:"真声爆发",falsetto:"假音"},tok.technique)}</select></label>
      <label>滑音<select name="pitch_glide">${optionsFor({none:"无",scoop:"滑入",fall_off:"下滑",portamento:"连音"},tok.pitch_glide)}</select></label>
      <label>颤音深度<input name="vibrato_depth" type="number" min="0" max="1" step=".01" placeholder="自动" value="${tok.vibrato_depth>=0?Number(tok.vibrato_depth):""}"></label>
      <label>连唱 ~<input type="checkbox" name="melisma" ${tok.melisma?"checked":""}></label>
      <label>换气 &lt;breath&gt;<input type="checkbox" name="breath_before" ${tok.breath_before?"checked":""}></label>
      <div class="detail-actions"><button class="btn-subtle" type="button" data-close-dialog="1">取消</button><button class="btn-aurora" type="submit">应用</button></div></form>`;
    const owner=getBlueprint()?.sections?.find(s=>s.lyric_tokens?.includes(tok));
    if(owner)showRhymes(owner,tok,box?.querySelector?.<HTMLElement>("[data-rhymes]")).catch(err=>showToast(err.message,"warn"));
    box?.querySelector?.<HTMLElement>("[data-close-dialog]")?.addEventListener("click",()=>box?.close?.());
    box?.querySelector?.("form")?.addEventListener("submit",event=>{
      const data=new FormData(event.target as HTMLFormElement);
      for(const key of ["phonetic_override","technique","pitch_glide"]) tok[key]=data.get(key);
      tok.vibrato_depth=Number(data.get("vibrato_depth")||-1);
      for(const key of ["breath_before","melisma"]) tok[key]=data.has(key);
      scope._tokenPatch=true;
      scheduleBlueprintSave({sections:getBlueprint()?.sections});
      void flushBlueprintSave();
      renderLyricsTab();
      renderPreviewTab();
    });
    box?.showModal?.();
  }

  function editFx(tr: WireRecord) {
    const box=byId("fx-drawer");
    if(!box) return;
    const controls=[["comp_amount","稳压压缩",.35],["deesser_amount","去齿音",.4],
      ["reverb_predelay_ms","预延迟 ms",24],["vocal_pocket_duck","中频避让",.3]];
    box.innerHTML=`<form method="dialog"><strong>FX · ${escapeHtml(tr.label||tr.name)}</strong>`+
      controls.map(([key,label,init])=>`<label>${label}<input type="range" name="${key}" min="0"
        max="${init===24?250:1}" step="${init===24?1:.01}" value="${Number(tr[key]??init)}"><output>${Number(tr[key]??init)}</output></label>`).join("")+
      '<button class="btn-subtle">关闭</button></form>';
    box?.querySelectorAll?.("input")?.forEach(input=>{
      input?.addEventListener("input",()=>{
        const output=input?.nextElementSibling;
        if(output) output.textContent=input.value;
      });
      input?.addEventListener("change",()=>updateMixTrack(tr.name,{[input.name]:Number(input.value)}));
    });
    box?.showModal?.();
  }

  let laneMode="velocity", dragNode=null;
  const laneRanges={volume:[0,1.5,1],pan:[-1,1,0],filter_cutoff:[180,18000,18000],reverb_send:[0,1,.2]};
  function laneInfo(m: RollMetrics) {
    const bp=getBlueprint(),name=byId("lane-master")?.checked?"master":rollTrackName();
    const start=bp.sections.slice(0,bp.sections.indexOf(m.sec)).reduce((b,s)=>b+s.bars*barLength(),0);
    const [lo,hi,fallback]=laneRanges[laneMode]||[0,127,85];
    const track=bp.tracks_mix?.find(t=>t.name===name);
    const initial=track?.[laneMode]??(name==="master" && laneMode==="reverb_send"?0:fallback);
    const points=bp.automation_lanes?.[name]?.[laneMode]||[];
    const x=b=>PIANO_KEY_W+(b-start)*m.beatW,y=v=>51-46*(v-lo)/(hi-lo);
    return {bp,name,start,lo,hi,initial,points,x,y};
  }
  function drawEnvelope(ctx: CanvasRenderingContext2D,m: RollMetrics) {
    if(!m.sec)return;
    const {start,initial,points,x,y}=laneInfo(m);
    const end=start+m.totalBeats;
    ctx.strokeStyle=ctx.fillStyle;
    ctx.fillText(({volume:"VOL",filter_cutoff:"FLT",pan:"PAN",reverb_send:"REV"})[laneMode],8,31);
    ctx.save();
    ctx.beginPath();ctx.rect(PIANO_KEY_W,0,m.cssW-PIANO_KEY_W,56);ctx.clip();
    for(let b=start;b<=end;b++){
      ctx.globalAlpha=b%barLength()===0?.32:.11;
      ctx.fillRect(x(b),0,1,56);
    }
    ctx.globalAlpha=1;ctx.lineWidth=1.6;
    ctx.beginPath();
    ctx.moveTo(x(Math.min(start,points[0]?.beat??start)),y(points[0]?.value??initial));
    for(const p of points)ctx.lineTo(x(p.beat),y(p.value));
    ctx.lineTo(x(Math.max(end,points.at(-1)?.beat??end)),y(points.at(-1)?.value??initial));
    ctx.stroke();
    for(const p of points)if(p.beat>=start&&p.beat<=end){
      ctx.beginPath();ctx.arc(x(p.beat),y(p.value),4,0,Math.PI*2);ctx.fill();
    }
    ctx.restore();
  }
  function saveEnvelope(){
    const bp=getBlueprint();
    if(!bp)return;
    dragNode=null;
    synth.setBlueprint(bp);
    scheduleBlueprintSave({automation_lanes:bp.automation_lanes});
    drawPianoRoll();
  }
  function editEnvelope(e: PointerEvent | MouseEvent,remove=false) {
    const m=getRollMetrics(),rect=byId("velocity-lane")?.getBoundingClientRect?.();
    if(!m.sec||!rect||m.sec.locked)return;
    const {bp,name,start,points,lo,hi,x,y}=laneInfo(m);
    const px=e.clientX-rect.left,py=e.clientY-rect.top;
    const beat=start+Math.max(0,Math.min(m.totalBeats,Math.round((px-PIANO_KEY_W)/m.beatW*16)/16));
    const value=Number((lo+(hi-lo)*Math.max(0,Math.min(1,(51-py)/46))).toFixed(3));
    const near=points.find(p=>Math.hypot(x(p.beat)-px,y(p.value)-py)<8);
    if(remove){
      if(near){points.splice(points.indexOf(near),1);saveEnvelope();}
      return;
    }
    const lanes=((bp.automation_lanes??={})[name]??={});
    lanes[laneMode]=points;
    dragNode??=near||points.find(p=>p.beat===beat)||{};
    if(!points.some(p=>p!==dragNode&&p.beat===beat))dragNode.beat=beat;
    dragNode.value=value;
    if(!points.includes(dragNode))points.push(dragNode);
    points.sort((a,b)=>a.beat-b.beat);
    const out=byId("lane-value");
    if(out)out.textContent=name+" · "+beat+" ♩ / "+value+(laneMode==="filter_cutoff"?" Hz":"");
    drawVelocity(m,global.devicePixelRatio||1);
  }
  function bindLanes(){
    byId("lane-tools")?.querySelectorAll?.<HTMLButtonElement>("[data-lane]")?.forEach(btn=>btn?.addEventListener?.("click",()=>{
      laneMode=btn?.dataset?.lane;
      byId("lane-tools")?.querySelectorAll?.<HTMLButtonElement>("[data-lane]")?.forEach(b=>b?.setAttribute?.("aria-pressed",String(b===btn)));
      drawPianoRoll();
    }));
    byId("lane-master")?.addEventListener?.("change",drawPianoRoll);
    byId("lane-reset")?.addEventListener?.("click",()=>{
      const m=getRollMetrics();
      if(!m.sec||m.sec.locked)return;
      const {bp,name}=laneInfo(m);
      if(bp.automation_lanes?.[name]){delete bp.automation_lanes[name];saveEnvelope();}
    });
    for(const event of ["contextmenu","dblclick"] as const)byId("velocity-lane")?.addEventListener?.(event,e=>{
      if(laneMode!=="velocity"){e.preventDefault();editEnvelope(e,true);}
    });
  }

  function drawVelocity(m: RollMetrics,dpr: number) {
    const canvas=byId("velocity-lane");
    const ctx=canvas?.getContext?.("2d");
    if(!ctx || typeof global.getComputedStyle !== "function") return;
    canvas.width=Math.round(m.cssW*dpr);
    canvas.height=56*dpr;
    canvas.style.width=m.cssW+"px";
    ctx.scale(dpr,dpr);
    ctx.fillStyle=global.getComputedStyle(canvas).color;
    if(laneMode!=="velocity")return drawEnvelope(ctx,m);
    ctx.fillText("VEL",8,30);
    for(const n of m.notes){
      const strength=(n.velocity??85)/127;
      ctx.globalAlpha=.35+.65*strength;
      ctx.fillRect(PIANO_KEY_W+n.beat*m.beatW,54-50*strength,Math.min(9,m.beatW*.2),50*strength);
    }
  }

  function bindVelocity(){
    const lane=byId("velocity-lane");
    let last=null;
    function paint(e){
      const m=getRollMetrics(), rect=lane?.getBoundingClientRect?.();
      if(!rect || !m.sec || m.sec.locked) return;
      const x=e.clientX-rect.left-PIANO_KEY_W;
      const value=Math.max(1,Math.min(127,Math.round((54-e.clientY+rect.top)*127/50)));
      for(const note of m.notes){
        const pos=note.beat*m.beatW;
        if(pos<Math.min(last??x,x)-10||pos>Math.max(last??x,x)+4) continue;
        note.velocity=value;
        if(rollTrackName()==="chords"){
          const chord=m.sec.chords?.find(c=>c.beat===note.beat);
          if(chord) (chord.velocities??={})[note.pitch]=value;
        }
      }
      last=x;
      drawVelocity(m,global.devicePixelRatio||1);
    }
    lane?.addEventListener("pointerdown",e=>{if(e.button!==0)return;lane?.setPointerCapture?.(e.pointerId);if(laneMode==="velocity")paint(e);else editEnvelope(e);});
    lane?.addEventListener("pointermove",e=>{if(last!==null)paint(e);else if(dragNode)editEnvelope(e);});
    lane?.addEventListener("lostpointercapture",()=>{
      if(dragNode)return saveEnvelope();
      if(last===null)return;
      last=null;
      synth.setBlueprint(getBlueprint());
      scheduleBlueprintSave({sections:getBlueprint()?.sections});
    });
  }

  function setupStudioTools() {
    bindVelocity();bindLanes();bindPacks();
    byId("btn-ab-compare")?.addEventListener("click",()=>{
      const a=byId("compare-audio"),b=byId("rendered-audio");
      if(!a?.dataset?.reference || !b) return;
      if(state.transport.playSource!=="wav" || !state.transport.playing){
        const seconds=state.transport.playing ? state.transport.globalBeat*60/getBlueprint()?.bpm : b.currentTime;
        state.transport.playSource="wav";
        startPlayback(null,seconds||0);
      }
      if(Math.abs(a.currentTime-b.currentTime)>.04) a.currentTime=b.currentTime;
      compareMix(byId("btn-ab-compare")?.getAttribute?.("aria-pressed")!=="true");
    });
    byId("master-preset")?.addEventListener("change",e=>{
      const bp=getBlueprint();
      if(!bp) return;
      bp.master_preset=(e.target as HTMLInputElement).value;
      scheduleBlueprintSave({master_preset:bp.master_preset});
    });
    setupPanels();
    const finder = byId("project-finder");
    const query = byId("project-query");
    function search() {
      const matches = byId("project-matches");
      if (!matches) return;
      matches.innerHTML = "";
      const term = query?.value.toLowerCase() || "";
      for (const item of state.projects.filter(p => (p.title + p.project_id).toLowerCase().includes(term))) {
        const choice = document.createElement("button");
        choice.textContent = item.title + " · " + item.bpm + " BPM";
        choice.onclick = () => { selectProject(item.project_id); if (finder) finder.hidden = true; };
        matches.appendChild(choice);
      }
      if (!matches.childElementCount) matches.textContent = "无匹配工程";
    }
    query?.addEventListener("input", search);
    byId("btn-search")?.addEventListener("click", () => {
      if (!finder) return;
      finder.hidden = !finder.hidden;
      if (!finder.hidden) { search(); query?.focus(); }
    });
    document.addEventListener("pointerdown", e => {
      if (finder && !(e.target as HTMLInputElement)?.closest?.("#project-finder,#btn-search")) finder.hidden = true;
      if (narrow() && !state.dockCollapsed && !(e.target as HTMLInputElement)?.closest?.(".left-dock,#btn-toggle-wish-dock,#drawer-shade,.modal-backdrop")) toggleWishDock(true);
    });
    byId("btn-rename")?.addEventListener("click", () => manageProject(false));
    byId("btn-duplicate")?.addEventListener("click", () => manageProject(true));
    byId("btn-undo")?.addEventListener("click", () => undoLastCopilotEdit());
    byId("btn-redo")?.addEventListener("click", () => undoLastCopilotEdit(true));
    byId("roll-track")?.addEventListener("change", e => {
      state.rollLayer = (e.target as HTMLInputElement).value;
      renderPianoRollTab();
    });
    byId("roll-zoom")?.addEventListener("input", e => {
      const value = Number((e.target as HTMLInputElement).value);
      const label = byId("zoom-value");
      if (label) label.textContent = value.toFixed(1);
      const canvas = byId("piano-roll-canvas");
      if (canvas) canvas.style.width = Math.max(.5, Math.min(value,2.5))*100 + "%";
      drawPianoRoll();
    });
    byId("drum-mode")?.addEventListener("change", () => renderDrumMatrix(getActiveSection()));
    byId("fill-enabled")?.addEventListener("change", e => {
      const sec = getActiveSection();
      if (!sec || sec.locked) return;
      sec.has_drum_fill = (e.target as HTMLInputElement).checked;
      synth.setBlueprint(getBlueprint());
      scheduleBlueprintSave({sections:getBlueprint().sections});
    });
    const range = byId("transport-seek");
    range?.addEventListener("input", () => { state.scrubbing = true; paintSeek(Number(range.value)); });
    range?.addEventListener("change", () => { state.scrubbing = false; seek(Number(range.value)); });
    range?.addEventListener("pointercancel", () => { state.scrubbing = false; });
    byId("clear-ms")?.addEventListener("click", () => {
      const bp = getBlueprint();
      if (!bp) return;
      bp.tracks_mix.forEach(tr => { tr.solo = tr.mute = false; });
      synth.applyTracksMix(bp.tracks_mix);
      renderMixerDock();
      scheduleBlueprintSave({ tracks_mix: bp.tracks_mix });
    });
    const voices = byId("voice-card");
    let cards: Record<string, string> = {};
    try { cards = JSON.parse(preference("voices") || "{}") || {}; } catch {}
    for (const [id,name] of Object.entries(cards)) voices?.add?.(new Option(name,id));
    byId("voice-save")?.addEventListener("click", async () => {
      const file = byId("voice-file")?.files?.[0];
      if (!file) return showToast("请先选择自有授权 WAV 干声", "warn");
      const name = global.prompt("为授权音色命名", file.name.replace(/\.wav$/i,""))?.trim();
      if (!name) return;
      const body = new FormData();
      body.append("file",file);
      body.append("name",name);
      try {
        const result = await apiRequest("/api/voices",{method:"POST",body});
        cards[result.voice_id] = name;
        preference("voices", JSON.stringify(cards));
        voices?.add?.(new Option(name,result.voice_id,true,true));
        showToast("已保存音色卡","success");
      } catch(e) { showToast(e.message,"warn"); }
    });
    byId("repaint-run")?.addEventListener("click", () => {
      const section = byId("repaint-section")?.value;
      if (!section) return showToast("无可重绘段落","warn");
      closeModal("modal-engines");
      renderAudio({engine_mode:"ace_step_1_5",repaint_section_id:section}).catch(()=>{});
    });
  }

  return { runJob, optionsFor, chordColors, editToken, editFx, drawVelocity, setupStudioTools };
}
