"use strict";
const el=id=>document.getElementById(id);
let state={}, cloud=null, cloudKey="", requestedCloud="", pending=false, localError="", az=.7, elev=.6, zoom=1, drag=null;
let requestVersion=0, savedKey="", shownRun=null, previewKey="";
let cloudRequest=0, cloudRenderKey="", galleryCloud=null, selectedView=null;
const cameraView=el("camera-view");
function syncCamera(){
  const field=cameraView.contentDocument?.getElementById("camera-index");
  if(field&&!["starting","running","stopping"].includes(state.pipeline_status))field.value=el("camera").value;
}
cameraView.addEventListener("load",syncCamera);
el("camera").addEventListener("change",syncCamera);
window.addEventListener("message",event=>{
  if(event.origin!==location.origin||event.source!==cameraView.contentWindow||event.data?.type!=="peekabot-compact-height")return;
  const height=event.data.height;
  if(Number.isFinite(height)&&height>=80&&height<=1600)cameraView.style.height=height+"px";
});
function switchView(scene){
  el("cloud").hidden=!scene;el("map").hidden=scene;
  el("show-scene").setAttribute("aria-pressed",String(scene));
  el("show-map").setAttribute("aria-pressed",String(!scene));
  cloudRenderKey="";drawCloud();drawMap();
}
el("show-scene").onclick=()=>switchView(true);
el("show-map").onclick=()=>switchView(false);
el("reset-view").onclick=()=>{az=.7;elev=.6;zoom=1;drawCloud();};
const stages=[["calibrate","Intrinsics"],["scan","Scan room"],["reconstruct","Reconstruct"],["align","Metric validation"],["localize","Localize"],["track","Track"],["plan","Plan recovery"]];
for (let i=0;i<9;i++){
  const tr=document.createElement("tr"), td=document.createElement("td");
  td.textContent=i+(i>=6?" · test":"");tr.append(td);
  for(const axis of ["x","y","z"]){
    const cell=document.createElement("td"), inp=document.createElement("input");
    inp.type="number";inp.step=".001";inp.id="tag-"+i+"-"+axis;
    inp.setAttribute("aria-label","Tag "+i+" "+axis+" metres");cell.append(inp);tr.append(cell);
  }
  el("survey").append(tr);
  const tag=document.createElement("div"), img=document.createElement("img"), label=document.createElement("div");
  tag.className="tag";img.dataset.src="/api/v1/atlas/tag/"+i+".png";img.alt="ArUco marker "+i;label.textContent="ID "+i;
  tag.append(img,label);el("tags").append(tag);
}
el("print").onclick=async()=>{
  try{
    await Promise.all(Array.from(el("tags").querySelectorAll("img"),async img=>{
      if(!img.getAttribute("src"))img.src=img.dataset.src;
      await img.decode();
    }));
    window.print();
  }catch{
    localError="Marker images could not load. Check the OpenCV ArUco installation.";
    el("error").textContent=localError;
  }
};
function num(id){
  const s=el(id).value.trim(), n=Number(s);
  if(!s||!Number.isFinite(n))throw Error("Enter a measured value for "+id);
  return n;
}
function payload(task){
  if(task==="load"){if(!el("saved").value)throw Error("Select a saved scene");return {task,run:el("saved").value};}
  if(task==="calibrate")return {task,camera:num("camera"),columns:num("columns"),rows:num("rows"),square_m:num("square")};
  if(task==="scan"){
    if(!el("static").checked)throw Error("Confirm that the room is empty of moving people");
    return {task,camera:num("camera"),keyframes:num("keyframes"),static_room:true,preview:true};
  }
  if(task==="reconstruct")return {task,device:el("device").value,
    max_views:el("reconstruction-views").value===""?null:Number(el("reconstruction-views").value),
    rerun:state.completed?.includes("reconstruct")===true};
  if(task==="align"){
    const markers=Array.from({length:9},(_,id)=>({id,world_xyz_m:["x","y","z"].map(a=>num("tag-"+id+"-"+a))}));
    return {task,survey:{fit:markers.slice(0,6),holdout:markers.slice(6)},
      bounds:{lower:[num("lx"),num("ly"),num("lz")],upper:[num("ux"),num("uy"),num("uz")],resolution:num("resolution")}};
  }
  if(task==="localize")return {task,noise:{translation_sigma_m:num("ts"),rotation_sigma_rad:num("rs"),pixel_sigma:num("ps")}};
  if(task==="plan")return {task,robot_xy:[num("rx"),num("ry")],robot_yaw:num("yaw")};
  if(task==="unplan")return {task:"plan",robot_xy:null,robot_yaw:0};
  if(task==="proxy")return {task,enabled:el("feet").checked};
  return {task};
}
async function sendAction(body){
  const response=await fetch("/api/v1/atlas/action",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  const result=await response.json();
  if(!response.ok)throw Error(result.detail||"Request rejected");
  return result;
}
async function act(task){
  if(pending)return;pending=true;requestVersion++;localError="";
  try{
    const body=payload(task);
    if(task==="new"&&state.run&&!window.confirm("Create a new scene? Existing files are retained, but this session will reset."))return;
    if((task==="scan"||task==="calibrate")&&!state.run){state=await sendAction({task:"new"});render();}
    state=await sendAction(body);render();
  }catch(e){localError=String(e.message||e);el("error").textContent=localError;}
  finally{pending=false;}
}
el("import-video").onclick=()=>{
  if(pending)return;
  if(!el("static").checked){localError="Confirm that the room is empty of moving people";el("error").textContent=localError;return;}
  el("video-file").click();
};
el("video-file").onchange=async()=>{
  const file=el("video-file").files?.[0];el("video-file").value="";
  if(!file||pending)return;
  pending=true;requestVersion++;localError="";
  try{
    if(!el("static").checked)throw Error("Confirm a static room");
    const extension=file.name.split(".").pop().toLowerCase();
    if(!["mov","mp4","m4v","avi"].includes(extension)||file.size===0||file.size>512*1024*1024)
      throw Error("Choose a nonempty MOV or MP4 (maximum 512 MiB)");
    const keyframes=num("keyframes");
    if(!Number.isInteger(keyframes)||keyframes<3||keyframes>24)throw Error("Choose 3–24 keyframes");
    if(!state.run){state=await sendAction({task:"new"});render();}
    el("status").textContent="Importing local video…";
    el("import-video").disabled=true;
    const query=new URLSearchParams({run:state.run,extension,keyframes:String(keyframes),static_room:"true"});
    const response=await fetch("/api/v1/atlas/import-video?"+query,{method:"POST",body:file});
    const result=await response.json();
    if(!response.ok)throw Error(typeof result.detail==="string"?result.detail:"Video import rejected");
    state=result;render();
  }catch(e){localError=String(e.message||e);el("error").textContent=localError;}
  finally{pending=false;render();}
};
for(const b of document.querySelectorAll("[data-action]"))b.onclick=()=>act(b.dataset.action);
el("feet").onchange=()=>act("proxy");
function canvas(id){
  const c=el(id),r=c.getBoundingClientRect(),d=Math.min(devicePixelRatio||1,2);
  const w=Math.max(1,Math.round(r.width*d)),h=Math.max(1,Math.round(r.height*d));
  if(c.width!==w||c.height!==h){c.width=w;c.height=h;}
  const g=c.getContext("2d");g.setTransform(d,0,0,d,0,0);g.clearRect(0,0,r.width,r.height);
  return [g,r.width,r.height];
}
function message(g,w,h,text){g.fillStyle="#a8b7c9";g.font="13px system-ui";g.textAlign="center";g.fillText(text,w/2,h/2);g.textAlign="left";}
function extent(points){
  let lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];
  for(const p of points)for(let a=0;a<3;a++){lo[a]=Math.min(lo[a],p[a]);hi[a]=Math.max(hi[a],p[a]);}
  return [lo,hi];
}
function renderGallery(){
  if(galleryCloud===cloud)return;
  galleryCloud=cloud;selectedView=null;
  const gallery=el("keyframes-gallery");
  gallery.replaceChildren();
  for(const frame of cloud?.frames||[]){
    const button=document.createElement("button");
    button.type="button";button.className="secondary frame-card";
    button.setAttribute("aria-pressed","false");
    if(frame.image){const img=document.createElement("img");img.src=frame.image;img.alt="Processed RGB view "+(frame.index+1);button.append(img);}
    const caption=document.createElement("span");
    caption.textContent="View "+(frame.index+1)+" · "+frame.source+" · "+(100*frame.valid_fraction).toFixed(0)+"% valid";
    button.append(caption);
    const detail=document.createElement("small");
    detail.textContent=frame.translation_from_previous==null?"First view":
      "Δ position "+frame.translation_from_previous.toPrecision(3)+" "+(cloud.metric?"m":"model units")+" · Δ rotation "+frame.rotation_from_previous_deg.toFixed(1)+"°";
    button.append(detail);
    button.onclick=()=>{
      selectedView=selectedView===frame.index?null:frame.index;
      Array.from(gallery.children).forEach((child,i)=>child.setAttribute("aria-pressed",String((cloud.frames[i].index===selectedView))));
      drawCloud();
    };
    gallery.append(button);
  }
}
function drawCloud(){
  if(el("cloud").hidden)return;
  const rect=el("cloud").getBoundingClientRect();
  const renderKey=JSON.stringify([cloudKey,!!cloud,rect.width,rect.height,devicePixelRatio,az,elev,zoom,
    el("density").value,selectedView,state.pose?.T_WC,state.belief?.simulated_robot?.xy,
    state.belief?.belief?.mean,state.belief?.status]);
  if(renderKey===cloudRenderKey)return;
  cloudRenderKey=renderKey;
  const [g,w,h]=canvas("cloud");
  if(!cloud||!cloud.points.length){message(g,w,h,"Awaiting real reconstruction");return;}
  const pts=cloud.points, [lo,hi]=extent(pts),center=lo.map((x,i)=>(x+hi[i])/2);
  const scale=Math.min(w,h)*.8*zoom/Math.max(.001,...hi.map((x,i)=>x-lo[i]));
  const ca=Math.cos(az),sa=Math.sin(az),ce=Math.cos(elev),se=Math.sin(elev);
  function project(p){
    const x=p[0]-center[0],y=p[1]-center[1],z=p[2]-center[2],ry=sa*x+ca*y;
    return [w/2+scale*(ca*x-sa*y),h/2-scale*(ce*z-se*ry),ce*ry+se*z];
  }
  const count=Math.min(pts.length,Number(el("density").value)||12000);
  const order=pts.slice(0,count).map((p,i)=>[project(p),i]).sort((a,b)=>a[0][2]-b[0][2]);
  for(const [q,i] of order){const c=cloud.colors[i];g.fillStyle="rgb("+c.join(",")+")";g.fillRect(q[0],q[1],2,2);}
  const cameras=(cloud.cameras||[]).map(project);
  g.strokeStyle="#8cceff";g.lineWidth=1.5;g.beginPath();
  cameras.forEach(([x,y],index)=>index?g.lineTo(x,y):g.moveTo(x,y));
  g.stroke();
  g.fillStyle="#8cceff";for(const [x,y] of cameras){g.beginPath();g.arc(x,y,4,0,Math.PI*2);g.fill();}
  for(const frame of cloud.frames||[]){
    const origin=cameras[frame.index];
    if(!origin||!frame.frustum)continue;
    const corners=frame.frustum.map(project), selected=selectedView===frame.index;
    g.strokeStyle=selected?"#ffd580":"#8cceff88";g.lineWidth=selected?2:1;
    g.beginPath();
    for(const q of corners){g.moveTo(origin[0],origin[1]);g.lineTo(q[0],q[1]);}
    corners.forEach((q,i)=>i?g.lineTo(q[0],q[1]):g.moveTo(q[0],q[1]));
    g.closePath();g.stroke();
    if(selected||frame.index===0||frame.index===cameras.length-1){
      g.fillStyle=selected?"#ffd580":"#8cceff";g.font="12px system-ui";
      g.fillText(String(frame.index+1),origin[0]+6,origin[1]-5);
    }
  }
  const pose=state.pose;
  if(pose){const t=pose.T_WC,q=project([t[0][3],t[1][3],t[2][3]]);g.strokeStyle="#64b5ff";g.lineWidth=3;g.beginPath();g.arc(q[0],q[1],7,0,Math.PI*2);g.stroke();}
  const robot=state.belief?.simulated_robot;
  if(robot){const q=project([...robot.xy,0]);g.fillStyle="#c4a5ff";g.fillRect(q[0]-4,q[1]-4,8,8);}
  const b=state.belief?.belief;if(b){const q=project([b.mean[0],b.mean[1],0]);g.fillStyle=state.belief.status==="OBSERVED"?"#63d9a1":"#ffc46c";g.beginPath();g.arc(q[0],q[1],5,0,Math.PI*2);g.fill();}
}
el("density").onchange=()=>{drawCloud();updateCloudLabel();};
const c=el("cloud");
c.addEventListener("pointerdown",e=>{drag=[e.clientX,e.clientY];c.setPointerCapture(e.pointerId);});
c.addEventListener("pointermove",e=>{if(!drag)return;az+=(e.clientX-drag[0])*.008;elev=Math.max(-1.5,Math.min(1.5,elev+(e.clientY-drag[1])*.008));drag=[e.clientX,e.clientY];drawCloud();});
c.addEventListener("pointerup",()=>drag=null);c.addEventListener("pointercancel",()=>drag=null);
c.addEventListener("wheel",e=>{e.preventDefault();zoom=Math.max(.25,Math.min(6,zoom*Math.exp(-e.deltaY*.001)));drawCloud();},{passive:false});
function drawMap(){
  if(el("map").hidden)return;
  const [g,w,h]=canvas("map"),grid=cloud?.grid;
  if(!cloud?.metric||!grid){message(g,w,h,"Metric occupancy not validated");return;}
  const nx=grid.clear.length,ny=grid.clear[0].length,r=grid.resolution;
  const sc=Math.min((w-36)/(nx*r),(h-36)/(ny*r)),ox=(w-nx*r*sc)/2,oy=(h+ny*r*sc)/2;
  function xy(x,y){return [ox+(x-grid.origin[0])*sc,oy-(y-grid.origin[1])*sc];}
  g.save();g.beginPath();g.rect(ox,oy-ny*r*sc,nx*r*sc,ny*r*sc);g.clip();
  for(let i=0;i<nx;i++)for(let j=0;j<ny;j++){const occupancy=grid.occupancy?.[i]?.[j];g.fillStyle=occupancy===2?"#92565b":grid.clear[i][j]?"#3b6356":occupancy===1?"#354f50":"#353d48";g.fillRect(ox+i*r*sc,oy-(j+1)*r*sc,r*sc+.3,r*sc+.3);}
  const pose=state.pose;
  if(pose){const t=pose.T_WC,q=xy(t[0][3],t[1][3]);g.fillStyle="#8cceff";g.beginPath();g.arc(...q,5,0,2*Math.PI);g.fill();g.strokeStyle="#8cceff";g.beginPath();g.moveTo(...q);g.lineTo(q[0]+t[0][2]*18,q[1]-t[1][2]*18);g.stroke();}
  const out=state.belief,b=out?.belief,robot=out?.simulated_robot;
  const trail=out?.observed_filter_trail||[];
  g.strokeStyle="#63d9a1";g.lineWidth=1.5;g.beginPath();
  trail.forEach((v,i)=>{const q=xy(...v.xy);if(i)g.lineTo(...q);else g.moveTo(...q);});g.stroke();
  if(b){
    const q=xy(b.mean[0],b.mean[1]),col=out.status==="OBSERVED"?"#63d9a1":"#ffc46c";
    if(out.predicted_trajectory?.length){
      g.strokeStyle="#ffc46c";g.lineWidth=1.5;g.setLineDash([4,3]);g.beginPath();
      out.predicted_trajectory.forEach((v,i)=>{const k=xy(...v.xy);if(i)g.lineTo(...k);else g.moveTo(...k);});
      g.stroke();g.setLineDash([]);
    }
    g.strokeStyle=col;g.fillStyle=out.status==="OBSERVED"?"#63d9a133":"#ffc46c33";g.lineWidth=2;
    g.beginPath();g.ellipse(q[0],q[1],Math.max(.1,b.ellipse95_m[0]*sc),Math.max(.1,b.ellipse95_m[1]*sc),-b.angle_rad,0,2*Math.PI);g.fill();g.stroke();
    g.fillStyle=col;g.beginPath();g.arc(...q,4,0,2*Math.PI);g.fill();
    for(const cand of out.candidates||[]){const k=xy(...cand.xy);g.fillStyle="#8fe1a6";g.beginPath();g.arc(...k,3,0,2*Math.PI);g.fill();}
    const best=out.candidates?.[0];
    if(best){g.strokeStyle="#63d9a1";g.lineWidth=3;g.beginPath();best.path_xy.forEach((p,i)=>{const k=xy(...p);if(i)g.lineTo(...k);else g.moveTo(...k);});g.stroke();const q=xy(...best.xy);g.beginPath();g.arc(...q,7,0,2*Math.PI);g.stroke();g.beginPath();g.moveTo(...q);g.lineTo(q[0]+20*Math.cos(best.yaw_rad),q[1]-20*Math.sin(best.yaw_rad));g.stroke();}
  }
  if(robot){
    g.strokeStyle="#c4a5ff";g.fillStyle="#c4a5ff";
    if(robot.path_xy){g.lineWidth=2;g.beginPath();robot.path_xy.forEach((p,i)=>{const k=xy(...p);if(i)g.lineTo(...k);else g.moveTo(...k);});g.stroke();}
    const q=xy(...robot.xy);
    g.fillRect(q[0]-4,q[1]-4,8,8);g.lineWidth=2;g.beginPath();g.moveTo(...q);
    g.lineTo(q[0]+16*Math.cos(robot.yaw_rad),q[1]-16*Math.sin(robot.yaw_rad));g.stroke();
  }
  g.restore();g.fillStyle="#a8b7c9";g.font="11px system-ui";g.fillText("World XY · metres",8,13);
}
function updateCloudLabel(){
  el("cloud-label").textContent=cloud?(cloud.metric?"Metric anchor gate passed":"Unvalidated reconstruction; scale not verified")
    +" · "+Math.min(cloud.points.length,Number(el("density").value)||12000)+" / "+cloud.points.length
    +" preview points · Drag to orbit; scroll to zoom.":"No reconstruction yet.";
}
function render(){
  const completed=state.completed||[], busy=!!state.busy, live=["starting","running","stopping"].includes(state.pipeline_status), tracking=busy&&state.stage==="track";
  const out=state.belief,b=out?.belief,robot=out?.simulated_robot;
  const runtime=state.runtime||{}, models=runtime.live?.models;
  const allowed={new:!busy&&!live,load:!busy&&!live,stop:busy,calibrate:!busy&&!live&&!completed.includes("calibrate"),scan:!busy&&!live&&runtime.atlas?.configured&&!completed.includes("scan"),reconstruct:!busy&&!live&&completed.includes("scan")&&!completed.includes("align"),align:!busy&&!live&&completed.includes("reconstruct")&&!completed.includes("align"),localize:!busy&&completed.includes("calibrate")&&completed.includes("align")&&runtime.live?.frame_current,track:!busy&&state.pose_current,plan:tracking&&state.pose_current,unplan:tracking&&state.pose_current};
  document.querySelector('[data-action="reconstruct"]').textContent=completed.includes("reconstruct")?"Reconstruct again":"Reconstruct scene";
  allowed.simulate=allowed.plan&&!!out?.candidates?.length&&!!robot&&robot.state!=="moving";
  allowed.refresh_preview=!busy&&!live&&completed.includes("reconstruct")&&runtime.atlas?.configured;
  el("import-video").disabled=pending||busy||live||!runtime.atlas?.configured||completed.includes("scan");
  el("reconstruction-views").disabled=busy||live;
  const cameraLocked=busy||completed.includes("calibrate")||(completed.includes("scan")&&state.scan_source!=="video");
  if(shownRun!==state.run||cameraLocked){shownRun=state.run;el("camera").value=state.camera??0;}
  el("camera").disabled=cameraLocked||live;syncCamera();
  const saved=state.saved||[], nextSavedKey=JSON.stringify(saved);
  if(nextSavedKey!==savedKey){
    const selected=el("saved").value;
    el("saved").replaceChildren(new Option("Saved scene…",""),...saved.map(s=>new Option(s.run.slice(0,8)+" · "+(s.completed.join(", ")||"empty"),s.run)));
    if(saved.some(s=>s.run===selected))el("saved").value=selected;
    savedKey=nextSavedKey;
  }
  for(const b of document.querySelectorAll("[data-action]"))b.disabled=!allowed[b.dataset.action];
  el("feet").disabled=!(tracking&&state.pose_current);el("feet").checked=!!state.feet_proxy;
  el("steps").replaceChildren(...stages.map(([key,name])=>{const n=document.createElement("span");n.className="step"+(completed.includes(key)?" done":"")+(state.stage===key?" active":"");n.textContent=name;return n;}));
  el("status").textContent=(state.run?state.run.slice(0,8)+" · ":"")+state.stage+" / "+state.status+" · Camera owner: "+(state.camera_owner||"available");
  el("runtime").textContent=[runtime.atlas?.configured?"Atlas interpreter configured":runtime.atlas?.detail,
    runtime.reconstruction?.configured?"MapAnything configured":runtime.reconstruction?.detail,
    models?`Live models ready · YOLO ${models.detector_device} · OSNet ${models.identity_device}`:`Live pipeline ${state.pipeline_status}`].filter(Boolean).join(" · ");
  el("error").textContent=localError||state.error||runtime.live?.error||"";el("log").textContent=state.log||"No job output yet.";
  el("scan-count").textContent=" Accepted keyframes: "+(state.scan_count||0)+(state.stage==="scan"&&busy?" / "+el("keyframes").value:"");
  const report=state.scan_selection;
  el("video-report").hidden=!report;
  el("video-report").textContent=report?"Video coverage "+(100*report.coverage_fraction).toFixed(0)+"% · "+report.candidate_count+" sharp candidates. "+(report.warnings||[]).join(" "):"";
  el("pose").textContent=state.pose_current?JSON.stringify(state.pose?.localization||{},null,2):"Physical pose unavailable / invalidated.";
  const capture=busy&&["calibrate","scan"].includes(state.stage);
  const pic=capture?(state.stage==="calibrate"&&state.preview?"preview":state.stage==="scan"?
    (state.scan_live_revision?"scan_live":state.scan_count?"scan":null):null):null;
  el("preview").hidden=!pic;el("scan-wait").hidden=!capture||!!pic;cameraView.hidden=capture;
  const nextPreviewKey=pic?`${state.run}:${pic}:${pic==="scan_live"?state.scan_live_revision:pic==="scan"?state.scan_count:Date.now()}`:"";
  if(pic&&nextPreviewKey!==previewKey)el("preview").src="/api/v1/atlas/asset/"+pic+"?t="+Date.now();
  if(!pic&&previewKey)el("preview").removeAttribute("src");
  previewKey=nextPreviewKey;
  const videoCapture=capture&&state.stage==="scan"&&state.scan_source==="video";
  el("camera-heading").textContent=videoCapture?"Phone video · extracting views":"Webcam";
  el("camera-note").textContent=videoCapture?"Analyzing the entire recording. Preview is decoded video, not live webcam.":capture?(pic==="scan_live"?"Live scan preview · move slowly with overlapping views.":pic==="scan"?"Latest accepted keyframe (not continuous video).":state.stage==="calibrate"?"Calibration camera · move the measured board.":"Waiting for scan camera…"):
    live?"Click a detected person to enroll. Declare motion before moving the webcam.":completed.includes("scan")&&!completed.includes("reconstruct")?"Scan ready. Click Reconstruct scene; no markers required.":"Import a phone video or scan a static room.";
  const key=state.run+":"+(state.cloud_revision??(completed.includes("reconstruct")+":"+completed.includes("align")));
  if(!state.cloud){
    if(cloud||requestedCloud)cloudRequest++;
    cloud=null;cloudKey="";requestedCloud="";
  }else if(cloudKey!==key&&requestedCloud!==key){
    cloud=null;cloudKey="";requestedCloud=key;
    const serial=++cloudRequest;
    fetch("/api/v1/atlas/asset/cloud",{cache:"no-store"})
      .then(r=>{if(!r.ok)throw Error("Cloud unavailable");return r.json();})
      .then(j=>{if(serial===cloudRequest&&requestedCloud===key){cloud=j;cloudKey=key;render();}})
      .catch(e=>{if(serial===cloudRequest)localError=e.message;})
      .finally(()=>{if(serial===cloudRequest)requestedCloud="";});
  }
  renderGallery();
  el("download").hidden=!completed.includes("align");
  updateCloudLabel();
  const reconstruction=cloud?.reconstruction;
  const confidence=reconstruction?.confidence_p10_p50_p90;
  el("cloud-details").textContent=reconstruction?[
    [reconstruction.backend,reconstruction.device].filter(Boolean).join(" on "),
    Number.isFinite(reconstruction.inference_seconds)?`${reconstruction.inference_seconds.toFixed(1)} s inference`:null,
    `${(100*reconstruction.valid_fraction).toFixed(1)}% valid pixels`,
    confidence?`Learned confidence p10 / p50 / p90 ${confidence.map(x=>x.toFixed(2)).join(" / ")}`:null,
    Number.isFinite(reconstruction.total_valid_points)?reconstruction.total_valid_points.toLocaleString()+" valid source points":null,
    Number.isFinite(reconstruction.camera_span)?"Predicted camera span "+reconstruction.camera_span.toPrecision(3)+" "+(cloud.metric?"m":"model units"):null,
    Number.isFinite(reconstruction.relative_camera_span)?"Span / median range "+(100*reconstruction.relative_camera_span).toFixed(1)+"%":null,
    reconstruction.input_rgb_verified===true?"RGB association verified":reconstruction.input_rgb_verified===false?"RGB association not verified":null,
  ].filter(Boolean).join(" · "):"";
  el("cloud-warnings").textContent=(reconstruction?.warnings||[]).join(" ");
  el("cloud-warnings").hidden=!reconstruction?.warnings?.length;
  el("belief-status").textContent=out?.status||"UNKNOWN";el("gap").textContent=b?b.gap_s.toFixed(2)+" s":"—";el("score").textContent=out?.candidates?.length?out.candidates[0].score.toFixed(3):"—";
  el("robot-status").textContent=robot?.state||"—";
  el("belief-info").textContent=out?JSON.stringify({reason:out.reason,mean:b?.mean,observations:b?.observations,candidates:out.candidates?.length,best:out.candidates?.[0],simulated_robot:robot},null,2):"No fresh world belief.";
  drawCloud();drawMap();
}
async function poll(){
  const version=requestVersion;
  if(!pending){try{const r=await fetch("/api/v1/atlas/status",{cache:"no-store"});if(!r.ok)throw Error("Status unavailable");const next=await r.json();if(version===requestVersion){state=next;render();}}catch(e){if(version===requestVersion)el("error").textContent=String(e);}}
  setTimeout(poll,350);
}
window.addEventListener("resize",()=>{drawCloud();drawMap();});poll();
