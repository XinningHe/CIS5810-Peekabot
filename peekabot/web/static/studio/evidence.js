import {enrollmentAt,imageTarget,imagePoint} from "./target.js";
/** One physical camera, one visible viewport. Exact-token selection only. */
export class Evidence{
 constructor(el,api,onState=()=>{}){this.el=el;this.api=api;this.onState=onState;this.generation=0;this.liveBusy=false;this.liveKey=null;this.rawRun=null;this.rawFailed=false;this.shown=null;this.targetLabel="—";this.mode="live";el("raw-live").onerror=()=>{if(this.rawRun&&this.mode==="live"){this.rawFailed=true;this.empty("Stream interrupted","Reconnecting…");}};}
 reset(){this.leave();}
 setMode(mode){if(!["live","select","analysis"].includes(mode))throw Error("Invalid camera mode");if(mode===this.mode)return;this.mode=mode;this.generation++;this.shown=null;this.liveKey=null;this.el("live").dataset.select=String(mode==="select");this.el("camera-mode").hidden=mode==="live";this.stopRaw();this.empty(mode==="live"?"Live camera":"Waiting for analyzed frame",mode==="select"?"Click an observed person.":"Waiting for current evidence.");}
 selection(event){const c=this.el("live");if(this.mode!=="select"||c.hidden)return null;const p=imagePoint(c.getBoundingClientRect(),c.width,c.height,event.clientX,event.clientY);return p?enrollmentAt(this.shown,...p):null;}
 invalidateSelection(){this.shown=null;this.liveKey=null;this.el("live").hidden=true;}
 show(kind){for(const id of ["raw-live","live","source-empty"])this.el(id).hidden=id!==kind;}
 empty(title,text){this.el("empty-title").textContent=title;this.el("empty-text").textContent=text;this.show("source-empty");}
 stopRaw(){this.rawRun=null;this.rawFailed=false;this.el("raw-live").removeAttribute("src");}
 leave(){this.generation++;this.mode="live";this.shown=null;this.targetLabel="—";this.liveKey=null;this.stopRaw();this.el("camera-mode").hidden=true;this.el("live").hidden=true;this.el("analysis-caption").textContent="";}
 async live(){
  if(this.liveBusy)return;this.liveBusy=true;const generation=this.generation,el=this.el;
  try{
   const s=await this.api.state(),p=s.pipeline;if(generation!==this.generation)return;
   this.targetLabel=imageTarget(s);this.onState(s);
   if(generation!==this.generation)return;
   if(p?.status!=="running"){this.shown=null;this.stopRaw();this.liveKey=null;this.empty("Camera "+(p?.status||"off"),p?.error||"Waiting for camera.");el("source-state").textContent=p?.status||"Off";el("source-caption").textContent="No live image";el("camera-evidence").textContent="—";return;}
   el("source-state").textContent=this.mode==="select"?"Select target":this.mode==="analysis"?"Analyzed · inference FPS":"Live";
   el("camera-evidence").textContent=p.frame_stale?"Inference waiting":(p.tracks||[]).length+" tracks";
   if(this.mode==="live"){
    const preview=p.preview||{};
    if(preview.ready&&!preview.stale){
     if(this.rawRun!==p.run_id||this.rawFailed){this.stopRaw();this.rawRun=p.run_id;el("raw-live").src="/api/v1/pipeline/live.mjpg?run_id="+encodeURIComponent(p.run_id)+"&t="+Date.now();}
     this.show("raw-live");el("source-caption").textContent=preview.width+" × "+preview.height+" · native";
    }else{this.stopRaw();this.empty("Waiting for native preview",preview.error||"No fresh raw frame.");el("source-caption").textContent="No current raw observation";}
    el("analysis-caption").textContent=p.stationary?"Camera stationary declared":"Camera motion mode";return;
   }
   if(!p.frame_token||p.frame_stale){this.shown=null;this.liveKey=null;this.empty("Waiting for analyzed frame","No fresh evidence.");return;}
   const key=p.run_id+":"+p.frame_token+":"+s.epoch;if(key===this.liveKey){this.show("live");return;}
   const image=new Image();image.src="/api/v1/pipeline/frames/"+encodeURIComponent(p.frame_token)+".jpg?run_id="+encodeURIComponent(p.run_id);
   await image.decode();if(generation!==this.generation)return;
   const c=el("live"),g=c.getContext("2d");c.width=image.naturalWidth;c.height=image.naturalHeight;g.drawImage(image,0,0);
   for(const t of p.tracks||[]){if(t.observed!==true)continue;const [x,y,x2,y2]=t.bbox_xyxy,i=p.identity,verified=i?.status==="MATCH"&&i.candidate_track_id===t.track_id&&i.bound_track_id===t.track_id;g.strokeStyle=verified?"#e4eee9":"#a6afb6";g.lineWidth=3;g.strokeRect(x,y,x2-x,y2-y);g.fillStyle=g.strokeStyle;g.font="20px system-ui";g.fillText((verified?"Verified · ":"Track ")+t.track_id,x+4,Math.max(y-6,22));}
   const pred=p.prediction,v=pred?.value;
   if(this.mode==="analysis"&&pred?.coordinate_frame==="original_image_pixels"&&pred.image_size?.[0]===c.width&&pred.image_size?.[1]===c.height&&Array.isArray(v?.center)&&v.center.every(Number.isFinite)&&Number.isFinite(v.search_radius_px)&&v.search_radius_px>=0){g.strokeStyle="#d4b37e";g.lineWidth=3;g.setLineDash([6,5]);g.beginPath();g.arc(...v.center,v.search_radius_px,0,Math.PI*2);g.stroke();g.setLineDash([]);}
   this.shown={run_id:p.run_id,epoch:s.epoch,frame_token:p.frame_token,tracks:p.tracks||[]};this.liveKey=key;this.show("live");
   el("source-caption").textContent="Frame "+p.frame_id+" · synchronized analysis";el("analysis-caption").textContent=this.mode==="select"?"Click an observed person to enroll.":"Exact frame · image-space evidence";
  }catch(e){if(generation===this.generation){this.shown=null;this.liveKey=null;this.targetLabel="Awaiting evidence";this.empty("Camera preview unavailable",e.message);}}
  finally{this.liveBusy=false;}
 }
}
