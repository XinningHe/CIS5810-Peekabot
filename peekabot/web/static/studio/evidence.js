import {enrollmentAt,imageTarget} from "./target.js";
/** The evidence pane owns media lifecycle; never opens a second webcam. */
export class Evidence{
  constructor(el,api){this.el=el;this.api=api;this.generation=0;this.liveBusy=false;this.liveKey=null;this.kind="";this.rawRun=null;this.rawFailed=false;this.shown=null;this.targetLabel="—";el("raw-live").onerror=()=>{if(this.rawRun){this.rawFailed=true;this.empty("Stream interrupted","Reconnecting…");}};}
  reset(){this.leave();}
  selection(event){const c=this.el("live"),r=c.getBoundingClientRect();if(c.hidden||!this.el("analysis").open||!r.width||!r.height)return null;return enrollmentAt(this.shown,(event.clientX-r.left)*c.width/r.width,(event.clientY-r.top)*c.height/r.height);}
  invalidateSelection(){this.shown=null;this.liveKey=null;this.el("live").hidden=true;}
  show(kind){this.kind=kind;for(const id of ["raw-live","source-empty"])this.el(id).hidden=id!==kind;}
  empty(title,text){this.el("empty-title").textContent=title;this.el("empty-text").textContent=text;this.show("source-empty");}
  stopRaw(){this.rawRun=null;this.rawFailed=false;this.el("raw-live").removeAttribute("src");}
  leave(){this.generation++;this.shown=null;this.targetLabel="—";this.liveKey=null;this.stopRaw();this.el("live").hidden=true;this.el("analysis-caption").textContent="No current inference evidence.";}
  async live(){
    if(this.liveBusy)return;this.liveBusy=true;const generation=this.generation,el=this.el;
    try{
      const s=await this.api.state(),p=s.pipeline;if(generation!==this.generation)return;
      el("source-state").textContent=p?.status==="running"?"Live":p?.status||"Off";this.targetLabel=imageTarget(s);
      if(p?.status!=="running"){this.shown=null;this.stopRaw();this.liveKey=null;el("live").hidden=true;el("analysis-caption").textContent="No current inference evidence.";this.empty("Camera "+(p?.status||"off"),p?.error||"Waiting for the camera.");el("source-caption").textContent="No live image";el("camera-evidence").textContent="—";return;}
      const preview=p.preview||{};
      if(preview.ready&&!preview.stale){
        if(this.rawRun!==p.run_id||this.rawFailed){this.stopRaw();this.rawRun=p.run_id;el("raw-live").src="/api/v1/pipeline/live.mjpg?run_id="+encodeURIComponent(p.run_id)+"&t="+Date.now();}
        this.show("raw-live");el("source-caption").textContent=preview.width+" × "+preview.height+" · native";
      }else{
        this.stopRaw();this.empty(p.preview_enabled?"Waiting for native-resolution stream":"Legacy camera session",preview.error|| (p.preview_enabled?"No fresh raw frame yet.":"Stop and start the camera here to enable independent live video."));el("source-caption").textContent="No current raw observation";
      }
      // Only a separate, explicitly labeled exact-token snapshot receives detection boxes.
      if(!p.frame_token||p.frame_stale){this.shown=null;this.liveKey=null;el("live").hidden=true;el("camera-evidence").textContent="Inference waiting";el("analysis-caption").textContent="No fresh analyzed frame.";return;}
      el("camera-evidence").textContent=(p.tracks||[]).length+" tracks";
      if(!el("analysis").open){this.shown=null;el("live").hidden=true;this.liveKey=null;return;}
      const key=p.run_id+":"+p.frame_token+":"+s.epoch;
      if(key===this.liveKey){el("live").hidden=false;return;}
      const image=new Image();image.src="/api/v1/pipeline/frames/"+encodeURIComponent(p.frame_token)+".jpg?run_id="+encodeURIComponent(p.run_id);
      await image.decode();if(generation!==this.generation||!el("analysis").open)return;
      const c=el("live"),g=c.getContext("2d");c.width=image.naturalWidth;c.height=image.naturalHeight;g.drawImage(image,0,0);
      for(const t of p.tracks||[]){const [x,y,x2,y2]=t.bbox_xyxy,i=p.identity,verified=i?.status==="MATCH"&&i.candidate_track_id===t.track_id&&i.bound_track_id===t.track_id;g.strokeStyle=verified?"#80d0c6":"#85b7eb";g.lineWidth=3;g.strokeRect(x,y,x2-x,y2-y);g.fillStyle=g.strokeStyle;g.font="20px system-ui";g.fillText((verified?"Verified · ":"Track ")+t.track_id,x+4,Math.max(y-6,22));}
      this.shown={run_id:p.run_id,epoch:s.epoch,frame_token:p.frame_token,tracks:p.tracks||[]};this.liveKey=key;el("live").hidden=false;el("analysis-caption").textContent="Analyzed frame "+p.frame_id+" · "+(p.tracks||[]).length+" detected tracks · separate from raw live feed";
    }catch(e){if(generation===this.generation){this.shown=null;this.liveKey=null;this.targetLabel="Awaiting evidence";el("live").hidden=true;el("analysis-caption").textContent="Analyzed frame unavailable: "+e.message;if(!this.rawRun)this.empty("Camera preview unavailable",e.message);}}
    finally{this.liveBusy=false;}
  }
}
