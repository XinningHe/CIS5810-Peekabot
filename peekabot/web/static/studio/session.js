import {TrialReplay} from "./replay.js";
import {SegmentIndex} from "./segments.js";
import {soleCandidate} from "./target.js";
export class SelfEnroll{
 constructor(){this.cancel();}
 arm(now){this.until=now+15000;this.start=now+5000;this.key=null;this.token=null;this.count=0;}
 cancel(){this.until=0;this.start=0;this.key=null;this.token=null;this.count=0;}
 step(s,now){
  if(!this.until)return {};
  if(now>=this.until){this.cancel();return {message:"Enrollment cancelled. Try again with one person."};}
  if(now<this.start)return {message:"Face the camera · "+Math.ceil((this.start-now)/1000)+"s"};
  const c=soleCandidate(s);if(!c){this.key=null;this.token=null;this.count=0;return {message:"Stand alone in view"};}
  const key=JSON.stringify([c.run_id,c.epoch,c.track_id]);if(key!==this.key){this.key=key;this.token=null;this.count=0;}
  if(c.frame_token!==this.token){this.token=c.frame_token;this.count++;}
  if(this.count<3)return {message:"Hold still · "+this.count+"/3"};
  this.cancel();return {candidate:c,message:"Enrolling target"};
 }
}
/** Data follows the camera lifecycle. Screen capture remains explicit. */
export class ExperimentRecorder{
 constructor(el){
  this.el=el;this.active=false;this.pending=false;this.events=[];this.urls=[];this.recorder=null;this.stream=null;this.chunks=[];this.bytes=0;this.started=0;this.reason="";
  this.segments=new SegmentIndex();this.latestEvidence=null;this.replayRecording=null;
  this.cameraActive=false;this.suppressed=false;this.cameraStatus=null;this.part=0;this.dataBytes=0;this.savedDataBytes=0;this.savedVideoBytes=0;this.screenGeneration=0;
  this.recordings=new Map();this.files=[];this.recordingNumber=0;this.recordingId=null;this.receipt=null;this.exporting=false;this.cameraContext={};
  this.replay=new TrialReplay(el,{event:(kind,data)=>this.event(kind,data),onSaved:(blob,ext,recording)=>{this.retain("replay",blob,ext,recording);this.replayRecording=recording;const url=URL.createObjectURL(blob);this.urls.push(url);const video=this.el("trial-replay");if(video){video.src=url;video.hidden=false;}},onChange:()=>this.render()});
 }
 syncCamera(status,online=true,context={}){
  if(!online)return;
  const active=["starting","running","stopping"].includes(status);
  this.cameraContext={...context};
  if(active&&this.active&&this.recordingId)this.bindContext(this.recordingId,context);
  if(active&&!this.cameraActive){this.cameraActive=true;if(!this.suppressed&&!this.active)this.startData("automatic",context);}
  if(status!==this.cameraStatus){this.event("camera_status",{status,...context});this.cameraStatus=status;}
  if(!active&&this.cameraActive){this.cameraActive=false;this.stop("Camera session ended",false);this.suppressed=false;}
 }
 startData(origin="manual",context={}){
  if(this.active)return;
  if(this.savedDataBytes>=96*1024*1024){this.reason="Data storage limit · download and clear recordings";this.suppressed=true;this.render();return;}
  if(this.exporting)return;
  this.recordingId=++this.recordingNumber;this.recordings.set(this.recordingId,{recording:this.recordingId,scene_run:null,camera_run:null});this.bindContext(this.recordingId,{...this.cameraContext,...context});this.receipt=null;
  this.segments=new SegmentIndex();this.latestEvidence=null;this.segmentsSaved=false;
  this.suppressed=false;this.started=performance.now();this.events=[];this.dataBytes=0;this.part=1;this.active=true;this.reason="";
  this.event("start",{schema:"peekabot-ui-log/2",origin,sample_rate:"UI poll only",...context});this.replay.start(this.started,this.recordingId,Number(this.el("replay-fps")?.value)||8);this.render();
 }
 updateEvidence(p){
  if(p?.status==="running"&&!p.frame_stale&&Number.isFinite(p.t_capture_ns)&&p.run_id===this.recordings.get(this.recordingId)?.camera_run)this.latestEvidence={camera_run:p.run_id,capture_ns:p.t_capture_ns,frame_id:p.frame_id,performance:p.performance??null,received_ms:performance.now()};
  else this.latestEvidence=null;
 }
 anchor(){return this.latestEvidence&&performance.now()-this.latestEvidence.received_ms<=1500?{...this.latestEvidence,replay_s:Math.max(0,(performance.now()-this.started)/1000),utc:new Date().toISOString()}:null;}
 startSegment(label){
  if(!this.active||!this.segments.start(label,this.anchor()))return;
  this.event("segment_start",this.segments.open);this.render();
 }
 endSegment(complete=true){
  const entry=this.segments.end(this.anchor(),complete);if(!entry)return;
  this.event("segment_end",entry);this.render();
 }
 saveSegments(){
  if(this.segmentsSaved)return;
  this.segmentsSaved=true;
  if(this.segments.open)this.endSegment(false);
  if(this.segments.entries.length)this.retain("segments",new Blob([JSON.stringify({schema:"peekabot-segments/1",recording:this.recordingId,boundary_note:"Latest published capture timestamp and approximate composite video time; operator labels, not ground truth",segments:this.segments.entries},null,2)],{type:"application/json"}),"json",this.recordingId);
 }
 event(kind,data){
  if(!this.active)return;
  let line;
  try{line=JSON.stringify({utc:new Date().toISOString(),elapsed_ms:Math.round(performance.now()-this.started),kind,data})+"\n";}
  catch(e){line=JSON.stringify({kind:"serialization_error",data:{event:kind,message:String(e)}})+"\n";}
  const size=new TextEncoder().encode(line).length;
  if(size>8*1024*1024||this.savedDataBytes+this.dataBytes+size>96*1024*1024){
   this.reason="Data storage limit · download and clear recordings";this.suppressed=true;this.active=false;this.saveSegments();this.flushData();this.replay.stop(this.reason);this.stopScreen(this.reason);return;
  }
  if(this.events.length>=2500||this.dataBytes+size>8*1024*1024)this.flushData();
  this.events.push(line);this.dataBytes+=size;
 }
 flushData(){
  if(!this.events.length)return;
  const blob=new Blob(this.events,{type:"application/x-ndjson"});
  this.part++;this.retain("ui",blob,"jsonl",this.recordingId);
  this.savedDataBytes+=blob.size;this.events=[];this.dataBytes=0;
 }
 async start(screen){
  if(!screen){this.startData();return;}
  if(this.pending||this.recorder)return;
  if(this.savedVideoBytes>=256*1024*1024){this.reason="Video storage limit · download and clear recordings";this.render();return;}
  if(!this.active)this.startData();
  if(!this.active)return;
  const generation=++this.screenGeneration;
  this.pending=true;this.render();
  try{
   if(!navigator.mediaDevices?.getDisplayMedia||typeof MediaRecorder==="undefined")throw Error("Use macOS screen recording instead.");
   const stream=await navigator.mediaDevices.getDisplayMedia({video:true,audio:false});
   if(generation!==this.screenGeneration||!this.active){stream.getTracks().forEach(t=>t.stop());return;}
   const recording=this.recordingId;
   this.stream=stream;const media=new MediaRecorder(stream);this.recorder=media;this.chunks=[];this.bytes=0;
   media.ondataavailable=e=>{if(e.data.size){this.chunks.push(e.data);this.bytes+=e.data.size;if(this.bytes>=128*1024*1024||this.savedVideoBytes+this.bytes>=256*1024*1024)this.stopScreen("Screen video size limit");}};
   media.onstop=()=>{
    const mime=media.mimeType||"video/webm",blob=new Blob(this.chunks,{type:mime});
    if(blob.size){this.retain("screen",blob,mime.includes("mp4")?"mp4":"webm",recording);this.savedVideoBytes+=blob.size;}
    this.stream?.getTracks().forEach(t=>t.stop());this.stream=null;this.recorder=null;this.chunks=[];this.bytes=0;this.pending=false;this.render();
   };
   stream.getVideoTracks()[0].addEventListener("ended",()=>this.stopScreen("Screen sharing ended"),{once:true});
   media.start(1000);this.event("screen_start",{audio:false});
  }catch(e){
   if(generation===this.screenGeneration){this.stream?.getTracks().forEach(t=>t.stop());this.stream=null;this.recorder=null;this.reason=String(e.message||e);this.event("screen_error",{message:this.reason});}
  }finally{if(generation===this.screenGeneration){this.pending=false;this.render();}}
 }
 stopScreen(reason="Screen stopped"){
  ++this.screenGeneration;
  if(this.recorder||this.pending)this.event("screen_stop",{reason});
  if(this.recorder&&this.recorder.state!=="inactive"){
   this.pending=true;this.recorder.stop();this.stream?.getTracks().forEach(t=>t.stop());
  }else if(!this.recorder){this.pending=false;this.stream?.getTracks().forEach(t=>t.stop());this.stream=null;}
  this.render();
 }
 bindContext(id,context){
  const r=this.recordings.get(id);if(!r)return;
  for(const key of ["scene_run","camera_run"])if(!r[key]&&context[key])r[key]=context[key];
 }
 retain(kind,blob,ext,recording){
  if(!this.recordings.has(recording))return;
  this.files.push({recording,kind,ext,blob});this.receipt=null;
 }
 get canExport(){return !this.active&&!this.cameraActive&&!this.pending&&!this.recorder&&!this.replay.busy&&!this.exporting&&this.recordings.size>0;}
 async exportAll(){
  if(!this.canExport)return;
  this.exporting=true;this.reason="Compressing trial archive";this.render();
  try{
   const header={schema:"peekabot-export/1",recordings:[...this.recordings.values()],files:this.files.map(({recording,kind,ext,blob})=>({recording,kind,ext,size:blob.size}))};
   const body=new Blob([JSON.stringify(header)+"\n",...this.files.map(f=>f.blob)],{type:"application/octet-stream"});
   const response=await fetch("/api/v1/trials/export",{method:"POST",body});
   if(!response.ok){const error=await response.json().catch(()=>({}));throw Error(error.detail||"Export failed: "+response.status);}
   const blob=await response.blob(),receipt=response.headers.get("X-Export-Receipt");
   if(!blob.size||!receipt)throw Error("Incomplete trial archive");
   this.el("record-downloads").replaceChildren();
   // Keep only replay URL and the most recent archive; previous ZIPs are redundant.
   const video=this.el("trial-replay"),keep=video?.getAttribute?.("src");
   for(const url of this.urls)if(url!==keep)URL.revokeObjectURL(url);
   this.urls=this.urls.filter(url=>url===keep);
   const url=this.link("Save trial ZIP",blob,"zip");
   this.receipt=receipt;this.reason="ZIP ready · save it, then Clear downloads";
   const a=this.el("record-downloads").lastElementChild;a?.click();
  }catch(e){this.reason=String(e.message||e);}
  finally{this.exporting=false;this.render();}
 }
 link(label,blob,ext){
  const url=URL.createObjectURL(blob);this.urls.push(url);
  const a=document.createElement("a");a.href=url;a.download="peekabot-"+new Date().toISOString().replace(/[:.]/g,"-")+"-"+this.urls.length+"."+ext;a.textContent=label;this.el("record-downloads").append(a);return url;
 }
 stop(reason="Stopped by operator",suppress=true){
  if(suppress)this.suppressed=true;
  this.replay.stop(reason);
  if(this.active){this.saveSegments();this.event("stop",{reason});this.active=false;this.flushData();}
  this.reason=reason;this.stopScreen(reason);this.render();
 }
 async clear(){
  if(this.active||this.cameraActive||this.pending||this.recorder||this.replay.busy||this.exporting)return;
  if(this.recordings.size&&!this.receipt){this.reason="Export the trial ZIP before clearing";this.render();return;}
  if(this.receipt){
   if(!window.confirm("Have you saved the trial ZIP? Clear exported local logs and all retained browser recordings?"))return;
   this.exporting=true;this.render();
   try{const response=await fetch("/api/v1/trials/clear?receipt="+encodeURIComponent(this.receipt),{method:"POST"});const result=await response.json();if(!response.ok)throw Error(result.detail||"Cleanup failed");this.reason="Cleared "+result.removed+" exported local files"+(result.retained?" · "+result.retained+" changed files preserved":"");}
   catch(e){this.reason=String(e.message||e);return;}
   finally{this.exporting=false;this.render();}
  }
  const video=this.el("trial-replay");if(video){video.pause?.();video.removeAttribute?.("src");video.load?.();video.hidden=true;}this.replay.clear();
  for(const url of this.urls)URL.revokeObjectURL(url);
  this.segments=new SegmentIndex();this.latestEvidence=null;this.replayRecording=null;
  this.urls=[];this.files=[];this.recordings.clear();this.receipt=null;this.recordingId=null;this.events=[];this.chunks=[];this.dataBytes=0;this.bytes=0;this.savedDataBytes=0;this.savedVideoBytes=0;this.el("record-downloads").replaceChildren();this.reason+=" · Browser recordings cleared";this.render();
 }
 render(){
  const e=this.el;
  e("record-data").disabled=this.active||this.exporting;
  e("record-export").disabled=!this.canExport;
  e("record-screen").disabled=this.pending||!!this.recorder;
  e("record-stop-screen").disabled=!this.recorder&&!this.pending;
  e("record-stop").disabled=!this.active&&!this.pending&&!this.recorder;
  e("record-clear").disabled=this.active||this.cameraActive||this.pending||!!this.recorder||this.replay.busy||this.exporting||!this.receipt;
  e("record-status").textContent=this.active?"Data recording · "+Math.round((performance.now()-this.started)/1000)+"s"+(this.recorder?" · Screen on":this.pending?" · Screen permission pending":"")+(this.reason?" · "+this.reason:""):this.reason||"Automatic data recording on camera start";
  if(this.replay.status)e("record-status").textContent+=" · "+this.replay.status;
  if(e("segment-start"))e("segment-start").disabled=!this.active||!this.anchor()||!!this.segments.open;
  if(e("segment-end"))e("segment-end").disabled=!this.active||!this.segments.open;
  if(e("segment-status"))e("segment-status").textContent=this.segments.open?"Recording "+this.segments.open.label+" #"+this.segments.open.id:this.segments.entries.length+" labeled segments";
  const list=e("segment-list");
  if(list&&typeof document!=="undefined"&&list.replaceChildren){
   list.replaceChildren(...this.segments.entries.map(v=>{const b=document.createElement("button");b.textContent=v.id+" · "+v.label+" · "+v.start.replay_s.toFixed(1)+"s"+(v.complete?"":" (incomplete)");b.disabled=this.replayRecording!==this.recordingId;b.onclick=()=>{const video=e("trial-replay");video.currentTime=v.start.replay_s;};return b;}));
  }
 }
}

/** Every prerequisite is explicit; enrollment and pose confirmation may occur in either order. */
export function worldReadiness({online,pending,status,cloud,placement,pipeline,feetProxy,targetHeight}){
 if(!online)return {ready:false,message:"Connect to local server"};
 if(!cloud?.demo||!cloud?.planning_grid)return {ready:false,message:"Import scene and build planning map"};
 if(pending)return {ready:false,message:"Preparing spatial tracking…"};
 if(status?.busy&&status.stage==="track"){
  if(!status.pose_current)return {ready:false,message:"Waiting for fresh camera evidence"};
  if(status.belief?.status==="OBSERVED")return {ready:false,message:"Spatial tracking ready · walk behind obstacle"};
  if(status.belief?.status==="PREDICTED")return {ready:false,message:["innovation_rejected","no_usable_box_projection","no_usable_height_landmark","no_usable_full_body_box","footpoint_proxy_not_enabled_or_clipped"].includes(status.belief.reason)?"Identity visible · waiting for usable spatial measurement":"Target lost · estimating search region"};
  const reason=status.belief?.reason;
  if(["no_usable_box_projection","no_usable_full_body_box","no_usable_height_landmark"].includes(reason))return {ready:false,message:"Waiting for usable box geometry · keep both sides of your body in view"};
  if(reason==="footpoint_proxy_not_enabled_or_clipped")return {ready:false,message:"Stand back · full body and feet must be visible"};
  if(reason&&reason!=="no_identity_observation")return {ready:false,message:"Waiting for ground observation: "+reason};
  return {ready:false,message:"Waiting for verified person measurement"};
 }
 if(status?.busy)return {ready:false,message:"Preparing spatial tracking…"};
 if(!placement?.confirmed)return {ready:false,message:"Place and confirm fixed camera pose"};
 if(pipeline?.status!=="running")return {ready:false,message:"Start camera"};
 if(!pipeline.stationary)return {ready:false,message:"Confirm camera is stationary"};
 if(targetHeight!==undefined){if(!Number.isFinite(targetHeight)||targetHeight<120||targetHeight>230)return {ready:false,message:"Enter target height 120–230 cm"};}
 if(targetHeight===undefined&&!feetProxy)return {ready:false,message:"Enable full-body ground proxy"};
 if(!pipeline.reference_token)return {ready:false,message:"Stand alone in view · automatic enrollment"};
 if(!pipeline.frame_token||pipeline.frame_stale)return {ready:false,message:"Waiting for fresh analyzed frame"};
 return {ready:true,message:"Ready to start spatial tracking"};
}

/** One automatic enrollment attempt per run. */
export function shouldAutoEnroll({pipeline,confirmed,armed,attemptedRun,pending,busy}){return !!(confirmed&&armed&&!pending&&!busy&&pipeline?.status==="running"&&pipeline.run_id&&!pipeline.reference_token&&pipeline.run_id!==attemptedRun);}
