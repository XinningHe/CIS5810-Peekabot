/** The evidence pane owns media lifecycle; never opens a second webcam. */
export class Evidence{
  constructor(el,api){this.el=el;this.api=api;this.url=null;this.run=null;this.file=null;this.imageKey=null;this.generation=0;this.liveBusy=false;this.liveKey=null;this.kind="";this.rawRun=null;this.rawFailed=false;el("raw-live").onerror=()=>{if(this.rawRun){this.rawFailed=true;this.empty("Live stream interrupted","Waiting to reconnect to the camera.");}};el("image").onerror=()=>{if(this.kind==="image")this.empty("Source image unavailable","Waiting for another source frame.");};el("video").onerror=()=>{if(this.kind==="video")this.empty("Browser cannot play this codec","Server extraction may still succeed. Inspect the processed views.");};}
  reset(){this.leave();if(this.url)URL.revokeObjectURL(this.url);this.url=null;this.run=null;this.file=null;this.imageKey=null;const v=this.el("video");v.pause();v.removeAttribute("src");v.load();this.el("image").removeAttribute("src");}
  setFile(f,run){this.reset();this.file=f;this.run=run;this.url=URL.createObjectURL(f);this.el("video").src=this.url;}
  show(kind){this.kind=kind;for(const id of ["video","image","raw-live","source-empty"])this.el(id).hidden=id!==kind;if(kind!=="video")this.el("video").pause();}
  empty(title,text){this.el("empty-title").textContent=title;this.el("empty-text").textContent=text;this.show("source-empty");}
  picture(url,key){if(this.imageKey!==key){this.imageKey=key;this.el("image").src=url;}if(this.el("image").complete&&!this.el("image").naturalWidth){this.empty("Source preview unavailable","Wait for another frame or inspect the saved views.");return;}this.show("image");}
  capture(s,f,key){const el=this.el;el("choose").hidden=false;el("source-title").textContent=s.scan_source==="video"||this.file?"Source video":"Camera evidence";el("source-state").textContent=s.scan_count?s.scan_count+" captured views":"";
    if(s.completed?.includes("import_scene")){el("choose").hidden=true;el("source-title").textContent="Imported scene";this.empty("Scene loaded","Start the camera to observe the physical environment.");el("source-caption").textContent="Estimated geometry · operator-guided demo only";return;}
    if(s.busy&&s.stage==="scan"&&s.scan_live_revision){const k=s.run+":"+s.scan_live_revision;this.picture("/api/v1/atlas/asset/scan_live?t="+encodeURIComponent(k),k);el("source-caption").textContent=s.scan_source==="video"?"Decoded recording · extracting views":"Live scan camera";return;}
    if(f?.image&&/^data:image\/(jpeg|png);base64,/.test(f.image)){this.picture(f.image,key+":"+f.index);el("source-caption").textContent="Processed RGB · view "+(f.index+1)+" · "+f.source;return;}
    if(this.url&&this.run===s.run&&!el("video").error){this.show("video");el("source-caption").textContent=this.file.name+" · local source";return;}
    if(s.scan_count){const k=s.run+":scan:"+s.scan_count;this.picture("/api/v1/atlas/asset/scan?t="+encodeURIComponent(k),k);el("source-caption").textContent="Latest saved keyframe";return;}
    this.empty(s.busy?"Waiting for source frames":"Bring in your room",s.busy?"Capture is running.":"Import a walkthrough video or capture overlapping webcam views.");el("source-caption").textContent="No source image available";}
  stopRaw(){this.rawRun=null;this.rawFailed=false;this.el("raw-live").removeAttribute("src");}
  leave(){this.generation++;this.liveKey=null;this.imageKey=null;this.stopRaw();this.el("live").hidden=true;this.el("analysis-caption").textContent="No current inference evidence.";}
  async live(){
    if(this.liveBusy)return;this.liveBusy=true;const generation=this.generation,el=this.el;
    try{
      const s=await this.api.state(),p=s.pipeline;if(generation!==this.generation)return;
      el("source-title").textContent="Physical camera";el("source-state").textContent=p?.status||"off";el("choose").hidden=true;
      if(p?.status!=="running"){this.stopRaw();this.liveKey=null;el("live").hidden=true;el("analysis-caption").textContent="No current inference evidence.";this.empty("Camera "+(p?.status||"off"),p?.error||"Waiting for the camera.");el("source-caption").textContent="No current observation";return;}
      const preview=p.preview||{};
      if(preview.ready&&!preview.stale){
        if(this.rawRun!==p.run_id||this.rawFailed){this.stopRaw();this.rawRun=p.run_id;el("raw-live").src="/api/v1/pipeline/live.mjpg?run_id="+encodeURIComponent(p.run_id)+"&t="+Date.now();}
        this.show("raw-live");el("source-caption").textContent=preview.width+" × "+preview.height+" · native capture pixels · independent of inference";
      }else{
        this.stopRaw();this.empty(p.preview_enabled?"Waiting for native-resolution stream":"Legacy camera session",preview.error|| (p.preview_enabled?"No fresh raw frame yet.":"Stop and start the camera here to enable independent live video."));el("source-caption").textContent="No current raw observation";
      }
      // Only a separate, explicitly labeled exact-token snapshot receives detection boxes.
      if(!p.frame_token||p.frame_stale){this.liveKey=null;el("live").hidden=true;el("analysis-caption").textContent="No fresh analyzed frame.";return;}
      if(!el("analysis").open){el("live").hidden=true;this.liveKey=null;return;}
      const key=p.run_id+":"+p.frame_token+":"+s.epoch;
      if(key===this.liveKey){el("live").hidden=false;return;}
      const image=new Image();image.src="/api/v1/pipeline/frames/"+encodeURIComponent(p.frame_token)+".jpg?run_id="+encodeURIComponent(p.run_id);
      await image.decode();if(generation!==this.generation||!el("analysis").open)return;
      const c=el("live"),g=c.getContext("2d");c.width=image.naturalWidth;c.height=image.naturalHeight;g.drawImage(image,0,0);
      for(const t of p.tracks||[]){const [x,y,x2,y2]=t.bbox_xyxy,i=p.identity,verified=i?.status==="MATCH"&&i.candidate_track_id===t.track_id&&i.bound_track_id===t.track_id;g.strokeStyle=verified?"#80d0c6":"#85b7eb";g.lineWidth=3;g.strokeRect(x,y,x2-x,y2-y);g.fillStyle=g.strokeStyle;g.font="20px system-ui";g.fillText((verified?"Verified · ":"Track ")+t.track_id,x+4,Math.max(y-6,22));}
      this.liveKey=key;el("live").hidden=false;el("analysis-caption").textContent="Analyzed frame "+p.frame_id+" · "+(p.tracks||[]).length+" detected tracks · separate from raw live feed";
    }catch(e){if(generation===this.generation){this.liveKey=null;el("live").hidden=true;el("analysis-caption").textContent="Analyzed frame unavailable: "+e.message;if(!this.rawRun)this.empty("Camera preview unavailable",e.message);}}
    finally{this.liveBusy=false;}
  }
}
