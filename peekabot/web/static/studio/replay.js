/** Local, permission-free composite of the actual camera viewport and planning canvas.
 * No screen-share, extra camera stream, frame request, or inference. The WebGL
 * map is copied immediately after drawing, before its buffer may be discarded.
 * The raw MJPEG and belief publications are asynchronous; this is a UI replay,
 * not a frame-synchronized inference recording.
 */
export const REPLAY_FPS=8,REPLAY_WIDTH=1280,REPLAY_HEIGHT=720;
const TRIAL_LIMIT=64*1024*1024,TOTAL_LIMIT=128*1024*1024;
export function fitRect(w,h,x,y,W,H){
 if(!(w>0&&h>0&&W>0&&H>0))return null;
 const k=Math.min(W/w,H/h);return [x+(W-w*k)/2,y+(H-h*k)/2,w*k,h*k];
}
export function replayCamera(raw,analyzed){
 if(raw&&!raw.hidden&&raw.naturalWidth>0&&raw.naturalHeight>0)return {source:raw,width:raw.naturalWidth,height:raw.naturalHeight,label:"Native camera · asynchronous"};
 if(analyzed&&!analyzed.hidden&&analyzed.width>0&&analyzed.height>0)return {source:analyzed,width:analyzed.width,height:analyzed.height,label:"Displayed analyzed frame"};
 return null;
}
export class TrialReplay{
 constructor(el,{event,onSaved,onChange}){
  this.el=el;this.event=event;this.onSaved=onSaved;this.onChange=onChange;
  this.current=null;this.finishing=new Set();this.savedBytes=0;this.status="";this.map=null;this.mapReady=false;this.mapStamp=null;
 }
 get busy(){return !!this.current||this.finishing.size>0;}
 clear(){if(this.busy)return;this.savedBytes=0;this.status="";this.map=null;this.mapReady=false;this.mapStamp=null;}
 captureMap(canvas,stamp){
  if(!this.current||!canvas.width||!canvas.height)return;
  if(!this.map){this.map=document.createElement("canvas");this.map.width=720;this.map.height=520;}
  const g=this.map.getContext("2d"),rect=fitRect(canvas.width,canvas.height,0,0,720,520);
  try{g.fillStyle="#11191e";g.fillRect(0,0,720,520);g.drawImage(canvas,...rect);this.mapReady=true;this.mapStamp=stamp??null;}
  catch(e){this.mapReady=false;this.mapStamp=null;this.event("replay_map_error",{message:String(e.message||e)});}
 }
 start(started,recording,fps=REPLAY_FPS){
  fps=[8,15,24,30].includes(fps)?fps:REPLAY_FPS;
  if(this.current)return;
  if(this.savedBytes+[...this.finishing].reduce((n,v)=>n+v.bytes,0)>=TOTAL_LIMIT){this.status="Replay storage limit · download and clear";this.onChange();return;}
  let stream=null;
  try{
   const canvas=document.createElement("canvas");canvas.width=REPLAY_WIDTH;canvas.height=REPLAY_HEIGHT;
   if(!canvas.captureStream||typeof MediaRecorder==="undefined")throw Error("Canvas video recording unavailable");
   const g=canvas.getContext("2d");if(!g)throw Error("Canvas drawing unavailable");
   const options={videoBitsPerSecond:1600000};
   for(const mime of ["video/webm;codecs=vp8","video/webm","video/mp4"]){if(MediaRecorder.isTypeSupported?.(mime)){options.mimeType=mime;break;}}
   stream=canvas.captureStream(fps);
   const media=new MediaRecorder(stream,options),trial={media,stream,g,canvas,chunks:[],bytes:0,started,recording,fps,timer:null,frames:0,cameraFrames:0,mapFrames:0,errors:0,reason:"Camera session ended"};
   this.current=trial;this.mapReady=false;this.mapStamp=null;this.status="Replay recording";
   media.ondataavailable=e=>{if(!e.data?.size)return;trial.chunks.push(e.data);trial.bytes+=e.data.size;const pending=[...this.finishing].reduce((n,v)=>n+v.bytes,0);if(trial.bytes>=TRIAL_LIMIT||this.savedBytes+pending+trial.bytes>=TOTAL_LIMIT){if(this.current===trial)this.stop("Replay storage limit");}};
   media.onstop=()=>{clearInterval(trial.timer);trial.stream.getTracks().forEach(t=>t.stop());this.finishing.delete(trial);if(this.current===trial)this.current=null;const mime=media.mimeType||"video/webm",blob=new Blob(trial.chunks,{type:mime});if(blob.size){this.savedBytes+=blob.size;this.onSaved(blob,mime.includes("mp4")?"mp4":"webm",trial.recording);}if(!this.current)this.status=blob.size?"Replay ready"+(trial.cameraFrames===0?" · no camera frames captured":"")+(trial.mapFrames===0?" · no map frames captured":"")+(trial.errors?" · capture warnings":""):"Replay empty";this.event("replay_finished",{frames:trial.frames,camera_frames:trial.cameraFrames,map_frames:trial.mapFrames,errors:trial.errors,bytes:blob.size,reason:trial.reason});this.onChange();};
   media.onerror=e=>{this.event("replay_error",{message:String(e.error?.message||"MediaRecorder error")});if(this.current===trial)this.stop("Video recorder error");};
   this.draw(trial);media.start(1000);trial.timer=setInterval(()=>this.draw(trial),1000/fps);
   this.event("replay_start",{fps,width:REPLAY_WIDTH,height:REPLAY_HEIGHT,source:"displayed_camera_and_rendered_map",synchronized:false,audio:false});this.onChange();
  }catch(e){stream?.getTracks().forEach(t=>t.stop());if(this.current){clearInterval(this.current.timer);this.current=null;}this.status="Replay unavailable: "+String(e.message||e);this.event("replay_error",{message:this.status});this.onChange();}
 }
 draw(t){
  if(this.current!==t)return;
  const g=t.g,el=this.el,txt=id=>el(id)?.textContent||"—";
  const text=(s,x,y,size=17,color="#e6edf2")=>{g.fillStyle=color;g.font=size+"px system-ui, sans-serif";g.fillText(String(s).slice(0,200),x,y);};
  const elapsed=Math.max(0,(performance.now()-t.started)/1000);
  try{
   g.fillStyle="#10171c";g.fillRect(0,0,1280,720);
   text("PEEKABOT  /  "+(txt("segment-status").startsWith("Recording")?txt("segment-status"):"LIVE TRIAL"),20,30,20);text(elapsed.toFixed(2)+" s   "+new Date().toISOString(),720,30,16,"#a6b7c3");
   text("CAMERA",20,66,16);text("PLANNING MAP",548,66,16);
   const cam=replayCamera(el("raw-live"),el("live"));
   g.fillStyle="#070b0e";g.fillRect(20,80,508,520);g.fillRect(548,80,712,520);
   if(cam){const rect=fitRect(cam.width,cam.height,20,80,508,520);try{g.drawImage(cam.source,...rect);t.cameraFrames++;}catch(e){t.errors++;text("Camera frame unavailable",40,340,18,"#ffbd70");}}
   else text(txt("empty-title"),40,340,18,"#a6b7c3");
   if(this.mapReady&&this.map){g.drawImage(this.map,548,80,712,520);t.mapFrames++;}else text("Waiting for planning map",565,340,18,"#a6b7c3");
   text(cam?.label||"No displayed camera frame",20,622,14,"#a6b7c3");text("Rendered map · belief frame "+(this.mapStamp??"—"),548,622,14,"#a6b7c3");
   text("TARGET: "+txt("target")+"    RECOVERY: "+txt("recovery")+"    POSE: "+txt("pose"),20,652,18);
   text(txt("recovery-detail").slice(0,142),20,678,15);text(txt("operator-cue").slice(0,142),20,702,14,"#a6b7c3");
   t.frames++;
  }catch(e){t.errors++;if(t.errors===1)this.event("replay_capture_error",{message:String(e.message||e)});}
 }
 stop(reason="Camera session ended"){
  const t=this.current;if(!t)return;
  this.current=null;this.finishing.add(t);clearInterval(t.timer);t.reason=reason;
  this.event("replay_stop",{reason,requested_fps:t.fps,draw_fps:t.frames/Math.max(.001,(performance.now()-t.started)/1000),frames:t.frames,camera_frames:t.cameraFrames,map_frames:t.mapFrames,errors:t.errors});
  this.status="Finalizing replay";
  if(t.media.state!=="inactive")t.media.stop();else{t.stream.getTracks().forEach(track=>track.stop());this.finishing.delete(t);this.status="Replay stopped";}
  this.onChange();
 }
}
