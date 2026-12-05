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
/** Explicit browser capture; bounded memory, no implicit microphone recording. */
export class ExperimentRecorder{
 constructor(el){this.el=el;this.active=false;this.pending=false;this.events=[];this.urls=[];this.recorder=null;this.stream=null;this.chunks=[];this.bytes=0;this.started=0;this.reason="";}
 event(kind,data){if(!this.active)return;if(this.events.length>=2500){this.stop("Event limit reached");return;}this.events.push({utc:new Date().toISOString(),elapsed_ms:Math.round(performance.now()-this.started),kind,data});}
 async start(screen){
  if(this.active||this.pending)return;this.pending=true;this.render();
  try{
   if(screen){if(!navigator.mediaDevices?.getDisplayMedia||typeof MediaRecorder==="undefined")throw Error("Use data-only or macOS screen recording.");
    this.stream=await navigator.mediaDevices.getDisplayMedia({video:true,audio:false});this.recorder=new MediaRecorder(this.stream);
    this.recorder.ondataavailable=e=>{if(e.data.size){this.chunks.push(e.data);this.bytes+=e.data.size;if(this.bytes>=128*1024*1024)this.stop("Video size limit");}};
    this.recorder.onstop=()=>{const mime=this.recorder.mimeType||"video/webm";this.link("Screen video",new Blob(this.chunks,{type:mime}),mime.includes("mp4")?"mp4":"webm");this.finish();};
    this.stream.getVideoTracks()[0].addEventListener("ended",()=>this.stop("Screen sharing ended"),{once:true});
   }
   for(const url of this.urls)URL.revokeObjectURL(url);this.urls=[];this.el("record-downloads").replaceChildren();
   this.started=performance.now();this.events=[];this.chunks=[];this.bytes=0;this.active=true;this.reason="";
   this.event("start",{schema:"peekabot-ui-log/1",sample_rate:"UI poll only"});this.timer=setTimeout(()=>this.stop("10 minute limit"),600000);
   if(this.recorder)this.recorder.start(1000);
  }catch(e){this.active=false;clearTimeout(this.timer);this.stream?.getTracks().forEach(t=>t.stop());this.stream=null;this.recorder=null;this.reason=e.message;}
  finally{this.pending=false;this.render();}
 }
 link(label,blob,ext){const url=URL.createObjectURL(blob);this.urls.push(url);const a=document.createElement("a");a.href=url;a.download="peekabot-"+new Date().toISOString().replace(/[:.]/g,"-")+"."+ext;a.textContent=label;this.el("record-downloads").append(a);}
 stop(reason="Stopped"){if(!this.active)return;this.reason=reason;this.active=false;this.events.push({utc:new Date().toISOString(),elapsed_ms:Math.round(performance.now()-this.started),kind:"stop",data:{reason}});clearTimeout(this.timer);if(this.recorder&&this.recorder.state!=="inactive"){this.pending=true;this.recorder.stop();this.stream?.getTracks().forEach(t=>t.stop());this.render();}else this.finish();}
 finish(){this.active=false;this.pending=false;this.stream?.getTracks().forEach(t=>t.stop());this.stream=null;this.recorder=null;this.link("UI data · JSONL",new Blob(this.events.map(e=>JSON.stringify(e)+"\n"),{type:"application/x-ndjson"}),"jsonl");this.events=[];this.chunks=[];this.render();}
 render(){const e=this.el;e("record-data").disabled=this.active||this.pending;e("record-screen").disabled=this.active||this.pending;e("record-stop").disabled=!this.active;e("record-status").textContent=this.active?"Recording · "+Math.round((performance.now()-this.started)/1000)+"s":this.pending?"Preparing recording…":this.reason||"Not recording";}
}

/** Every prerequisite is explicit; enrollment and pose confirmation may occur in either order. */
export function worldReadiness({online,pending,status,cloud,placement,pipeline,feetProxy,targetHeight}){
 if(!online)return {ready:false,message:"Connect to local server"};
 if(!cloud?.demo||!cloud?.planning_grid)return {ready:false,message:"Import scene and build planning map"};
 if(pending)return {ready:false,message:"Preparing spatial tracking…"};
 if(status?.busy&&status.stage==="track"){
  if(!status.pose_current)return {ready:false,message:"Waiting for fresh camera evidence"};
  if(status.belief?.status==="OBSERVED")return {ready:false,message:"Spatial tracking ready · walk behind obstacle"};
  if(status.belief?.status==="PREDICTED")return {ready:false,message:"Target lost · estimating search region"};
  const reason=status.belief?.reason;
  if(reason==="no_usable_height_landmark")return {ready:false,message:status.belief?.debug?.pose_error?"Pose model: "+status.belief.debug.pose_error:"Show nose or both shoulders · check camera height and tilt"};
  if(reason==="footpoint_proxy_not_enabled_or_clipped")return {ready:false,message:"Stand back · full body and feet must be visible"};
  if(reason&&reason!=="no_identity_observation")return {ready:false,message:"Waiting for ground observation: "+reason};
  return {ready:false,message:"Waiting for verified anatomical landmark"};
 }
 if(status?.busy)return {ready:false,message:"Preparing spatial tracking…"};
 if(!placement?.confirmed)return {ready:false,message:"Place and confirm fixed camera pose"};
 if(pipeline?.status!=="running")return {ready:false,message:"Start camera"};
 if(!pipeline.stationary)return {ready:false,message:"Confirm camera is stationary"};
 if(targetHeight!==undefined){if(!Number.isFinite(targetHeight)||targetHeight<120||targetHeight>230)return {ready:false,message:"Enter target height 120–230 cm"};}
 else if(!feetProxy)return {ready:false,message:"Enable full-body ground proxy"};
 if(!pipeline.reference_token)return {ready:false,message:"Enroll yourself or select a target"};
 if(!pipeline.frame_token||pipeline.frame_stale)return {ready:false,message:"Waiting for fresh analyzed frame"};
 return {ready:true,message:"Ready to start spatial tracking"};
}
