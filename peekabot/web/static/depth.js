/* Depth is an independent, explicitly selected fixed-screen surface estimate.
 * Images and measurements always share run/frame/selection identifiers. */
"use strict";
let depthClickMode=false, depthScope=null, depthImageToken=null;

/** Paint state even without intrinsics, identity enrollment or floor calibration. */
function renderDepth(data) {
  const p=data.pipeline, d=p?.depth, m=d?.measurement;
  const scope=p ? `${p.run_id}:${p.image_size}` : "off";
  if(scope!==depthScope) {depthScope=scope;depthClickMode=false;depthImageToken=null;}
  const running=p?.status==="running";
  const occupied=d && ["starting","running","stopping"].includes(d.status);
  element("depth-enable").disabled=!running || !!occupied;
  element("depth-disable").disabled=!running || !occupied;
  element("depth-select").disabled=!running || d?.status!=="running" || p.frame_stale;
  element("depth-record").disabled=!running || !m;
  for(const id of ["depth-source","depth-checkpoint","depth-device","depth-camera","depth-camera-key"]) element(id).disabled=!!occupied;
  element("depth-status").textContent=(d?.stale ? "STALE" : d?.status || "disabled").toUpperCase();
  element("depth-range").textContent=m?.valid && Number.isFinite(m.range_m) ? `Surface range: ${m.range_m.toFixed(3)} m` : "Surface range: unavailable";
  element("depth-forward").textContent=m?.valid && Number.isFinite(m.forward_depth_m) ? `Forward depth: ${m.forward_depth_m.toFixed(3)} m` : "Forward depth: unavailable";
  element("depth-quality").textContent=m ? `Frame ${m.frame_id} · age ${m.age_s.toFixed(2)} s · ${m.reason} · ${m.sample_count} valid pixels (${(m.coverage*100).toFixed(0)}%) · patch spread ${m.spread_m==null ? "unavailable" : m.spread_m.toFixed(3)+" m"}` :
    (d?.status==="running" ? "Select an interior visible-surface point. Awaiting a matching result; no range without intrinsics." : "Enable the metric model after starting video. No person enrollment required.");
  element("depth-error").textContent=d?.error || "";
  element("depth-click-mode").textContent=depthClickMode ? "Next live-video click selects a surface point; it will not enroll a person." : "Normal live-video clicks enroll a person.";
  element("depth-export").hidden=!p?.last_depth_record;
  if(p?.last_depth_record) {
    element("depth-export").href=`/api/v1/pipeline/depth/export?run_id=${encodeURIComponent(p.run_id)}`;
    element("depth-recorded").textContent=`Saved ${p.last_depth_record.sample_id} · ${p.last_depth_record.folder}. Keep independent tape labels separate.`;
  } else element("depth-recorded").textContent="";
  const canvas=element("depth-frame");
  if(!running || !m || d.stale) {canvas.hidden=true;depthImageToken=null;return;}
  const token=`${p.run_id}:${m.frame_id}:${m.selection_id}`;
  if(token===depthImageToken)return;
  depthImageToken=token;
  const image=new Image();
  image.onload=()=>{
    const now=current?.pipeline, measurement=now?.depth?.measurement;
    if(now?.status!=="running" || now.depth.stale || `${now.run_id}:${measurement?.frame_id}:${measurement?.selection_id}`!==token)return;
    canvas.width=image.naturalWidth;canvas.height=image.naturalHeight;
    const ctx=canvas.getContext("2d");ctx.drawImage(image,0,0);ctx.strokeStyle="#ffbc6a";ctx.lineWidth=3;
    if(measurement.raw_patch?.length) {ctx.beginPath();ctx.moveTo(...measurement.raw_patch[0]);for(const point of measurement.raw_patch.slice(1))ctx.lineTo(...point);ctx.closePath();ctx.stroke();}
    canvas.hidden=false;
  };
  image.onerror=()=>{if(depthImageToken===token){canvas.hidden=true;depthImageToken=null;}};
  image.src=`/api/v1/pipeline/depth/frame.jpg?run_id=${encodeURIComponent(p.run_id)}&frame_id=${m.frame_id}&selection_id=${encodeURIComponent(m.selection_id)}`;
}

/** Consume only depth-mode clicks; upstream handler guards run/epoch/frame freshness. */
function handleDepthClick(event,shown,canvas,rect) {
  if(!depthClickMode)return false;
  depthClickMode=false;
  if(current?.pipeline?.depth?.status!=="running")return true;
  pipelineCommand("depth/select",{frame_token:shown.frame_token,pixel:[(event.clientX-rect.left)*canvas.width/rect.width,(event.clientY-rect.top)*canvas.height/rect.height],radius:5});
  return true;
}

element("depth-enable").onclick=()=>pipelineCommand("depth",{enabled:true,source:element("depth-source").value,checkpoint:element("depth-checkpoint").value,device:element("depth-device").value,camera_path:element("depth-camera").value,camera_key:element("depth-camera-key").value,max_age_s:2.,input_size:518});
element("depth-disable").onclick=()=>{depthClickMode=false;return pipelineCommand("depth",{enabled:false});};
element("depth-select").onclick=()=>{depthClickMode=true;if(typeof spatialClickMode!=="undefined")spatialClickMode=null;renderDepth(current);};
element("depth-record").onclick=()=>pipelineCommand("depth/record",{placement_id:element("depth-placement").value.trim()});
