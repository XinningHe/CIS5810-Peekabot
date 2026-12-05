"use strict";
const el=id=>document.getElementById(id);
let state={}, cloud=null, cloudKey="", requestedCloud="", pending=false, localError="", az=.7, elev=.6, zoom=1, drag=null;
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
  tag.className="tag";img.src="/api/v1/atlas/tag/"+i+".png";img.alt="ArUco marker "+i;label.textContent="ID "+i;
  tag.append(img,label);el("tags").append(tag);
}
el("print").onclick=()=>window.print();
function num(id){
  const s=el(id).value.trim(), n=Number(s);
  if(!s||!Number.isFinite(n))throw Error("Enter a measured value for "+id);
  return n;
}
function payload(task){
  if(task==="load"){if(!el("saved").value)throw Error("Select a saved scene");return {task,run:el("saved").value};}
  if(task==="calibrate")return {task,camera:num("camera"),columns:num("columns"),rows:num("rows"),square_m:num("square")};
  if(task==="scan")return {task,keyframes:num("keyframes"),static_room:el("static").checked};
  if(task==="reconstruct")return {task,device:el("device").value};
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
async function act(task){
  if(pending)return;pending=true;localError="";
  try{
    const body=payload(task);
    if(task==="new"&&state.run&&!window.confirm("Create a new scene? Existing files are retained, but this session will reset."))return;
    const r=await fetch("/api/v1/atlas/action",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
    const j=await r.json();if(!r.ok)throw Error(j.detail||"Request rejected");
    state=j;render();
  }catch(e){localError=String(e.message||e);el("error").textContent=localError;}
  finally{pending=false;}
}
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
function drawCloud(){
  const [g,w,h]=canvas("cloud");
  if(!cloud||!cloud.points.length){message(g,w,h,"Awaiting real reconstruction");return;}
  const pts=cloud.points, [lo,hi]=extent(pts),center=lo.map((x,i)=>(x+hi[i])/2);
  const scale=Math.min(w,h)*.8*zoom/Math.max(.001,...hi.map((x,i)=>x-lo[i]));
  const ca=Math.cos(az),sa=Math.sin(az),ce=Math.cos(elev),se=Math.sin(elev);
  function project(p){
    const x=p[0]-center[0],y=p[1]-center[1],z=p[2]-center[2],ry=sa*x+ca*y;
    return [w/2+scale*(ca*x-sa*y),h/2-scale*(ce*z-se*ry),ce*ry+se*z];
  }
  const order=pts.map((p,i)=>[project(p),i]).sort((a,b)=>a[0][2]-b[0][2]);
  for(const [q,i] of order){const c=cloud.colors[i];g.fillStyle="rgb("+c.join(",")+")";g.fillRect(q[0],q[1],2,2);}
  g.fillStyle="#8cceff";for(const p of cloud.cameras||[]){const q=project(p);g.beginPath();g.arc(q[0],q[1],4,0,Math.PI*2);g.fill();}
  const pose=state.pose;
  if(pose){const t=pose.T_WC,q=project([t[0][3],t[1][3],t[2][3]]);g.strokeStyle="#64b5ff";g.lineWidth=3;g.beginPath();g.arc(q[0],q[1],7,0,Math.PI*2);g.stroke();}
  const b=state.belief?.belief;if(b){const q=project([b.mean[0],b.mean[1],0]);g.fillStyle=state.belief.status==="OBSERVED"?"#63d9a1":"#ffc46c";g.beginPath();g.arc(q[0],q[1],5,0,Math.PI*2);g.fill();}
}
const c=el("cloud");
c.addEventListener("pointerdown",e=>{drag=[e.clientX,e.clientY];c.setPointerCapture(e.pointerId);});
c.addEventListener("pointermove",e=>{if(!drag)return;az+=(e.clientX-drag[0])*.008;elev=Math.max(-1.5,Math.min(1.5,elev+(e.clientY-drag[1])*.008));drag=[e.clientX,e.clientY];drawCloud();});
c.addEventListener("pointerup",()=>drag=null);c.addEventListener("pointercancel",()=>drag=null);
c.addEventListener("wheel",e=>{e.preventDefault();zoom=Math.max(.25,Math.min(6,zoom*Math.exp(-e.deltaY*.001)));drawCloud();},{passive:false});
function drawMap(){
  const [g,w,h]=canvas("map"),grid=cloud?.grid;
  if(!cloud?.metric||!grid){message(g,w,h,"Metric occupancy not validated");return;}
  const nx=grid.clear.length,ny=grid.clear[0].length,r=grid.resolution;
  const sc=Math.min((w-36)/(nx*r),(h-36)/(ny*r)),ox=(w-nx*r*sc)/2,oy=(h+ny*r*sc)/2;
  function xy(x,y){return [ox+(x-grid.origin[0])*sc,oy-(y-grid.origin[1])*sc];}
  g.save();g.beginPath();g.rect(ox,oy-ny*r*sc,nx*r*sc,ny*r*sc);g.clip();
  for(let i=0;i<nx;i++)for(let j=0;j<ny;j++){const occupancy=grid.occupancy?.[i]?.[j];g.fillStyle=occupancy===2?"#92565b":grid.clear[i][j]?"#3b6356":occupancy===1?"#354f50":"#353d48";g.fillRect(ox+i*r*sc,oy-(j+1)*r*sc,r*sc+.3,r*sc+.3);}
  const pose=state.pose;
  if(pose){const t=pose.T_WC,q=xy(t[0][3],t[1][3]);g.fillStyle="#8cceff";g.beginPath();g.arc(...q,5,0,2*Math.PI);g.fill();g.strokeStyle="#8cceff";g.beginPath();g.moveTo(...q);g.lineTo(q[0]+t[0][2]*18,q[1]-t[1][2]*18);g.stroke();}
  const out=state.belief,b=out?.belief;
  if(b){
    const trail=out.observed_filter_trail||[];
    g.strokeStyle="#63d9a1";g.lineWidth=1.5;g.beginPath();
    trail.forEach((v,i)=>{const q=xy(...v.xy);if(i)g.lineTo(...q);else g.moveTo(...q);});g.stroke();
    const q=xy(b.mean[0],b.mean[1]),col=out.status==="OBSERVED"?"#63d9a1":"#ffc46c";
    g.strokeStyle=col;g.fillStyle=out.status==="OBSERVED"?"#63d9a133":"#ffc46c33";g.lineWidth=2;
    g.beginPath();g.ellipse(q[0],q[1],Math.max(.1,b.ellipse95_m[0]*sc),Math.max(.1,b.ellipse95_m[1]*sc),-b.angle_rad,0,2*Math.PI);g.fill();g.stroke();
    g.fillStyle=col;g.beginPath();g.arc(...q,4,0,2*Math.PI);g.fill();
    for(const cand of out.candidates||[]){const k=xy(...cand.xy);g.fillStyle="#8fe1a6";g.beginPath();g.arc(...k,3,0,2*Math.PI);g.fill();}
    const best=out.candidates?.[0];
    if(best){g.strokeStyle="#63d9a1";g.lineWidth=3;g.beginPath();best.path_xy.forEach((p,i)=>{const k=xy(...p);if(i)g.lineTo(...k);else g.moveTo(...k);});g.stroke();const q=xy(...best.xy);g.beginPath();g.arc(...q,7,0,2*Math.PI);g.stroke();g.beginPath();g.moveTo(...q);g.lineTo(q[0]+20*Math.cos(best.yaw_rad),q[1]-20*Math.sin(best.yaw_rad));g.stroke();}
  }
  g.restore();g.fillStyle="#a8b7c9";g.font="11px system-ui";g.fillText("World XY · metres · simulated plan only",8,13);
}
function render(){
  const completed=state.completed||[], busy=!!state.busy, live=["starting","running","stopping"].includes(state.pipeline_status), tracking=busy&&state.stage==="track";
  const allowed={new:!busy&&!live,load:!busy&&!live,stop:busy,calibrate:!!state.run&&!busy&&!live&&!completed.includes("calibrate"),scan:!busy&&!live&&completed.includes("calibrate")&&!completed.includes("scan"),reconstruct:!busy&&!live&&completed.includes("scan")&&!completed.includes("reconstruct"),align:!busy&&!live&&completed.includes("reconstruct")&&!completed.includes("align"),localize:!busy&&completed.includes("align")&&state.pipeline_status==="running",track:!busy&&state.pose_current,plan:tracking&&state.pose_current,unplan:tracking&&state.pose_current};
  const selected=el("saved").value;
  const options=[new Option("Saved scene…",""),...(state.saved||[]).map(s=>new Option(s.run.slice(0,8)+" · "+(s.completed.join(", ")||"empty"),s.run))];
  el("saved").replaceChildren(...options);
  el("saved").value=selected;
  for(const b of document.querySelectorAll("[data-action]"))b.disabled=!allowed[b.dataset.action];
  el("feet").disabled=!(tracking&&state.pose_current);el("feet").checked=!!state.feet_proxy;
  el("steps").replaceChildren(...stages.map(([key,name])=>{const n=document.createElement("span");n.className="step"+(completed.includes(key)?" done":"")+(state.stage===key?" active":"");n.textContent=name;return n;}));
  el("status").textContent=(state.run?state.run.slice(0,8)+" · ":"")+state.stage+" / "+state.status+" · Camera: "+state.pipeline_status;
  el("error").textContent=localError||state.error||"";el("log").textContent=state.log||"No job output yet.";
  el("scan-count").textContent=" Accepted keyframes: "+(state.scan_count||0);
  el("pose").textContent=state.pose_current?JSON.stringify(state.pose?.localization||{},null,2):"Physical pose unavailable / invalidated.";
  const pic=state.stage==="calibrate"&&state.preview?"preview":state.stage==="scan"&&state.scan_count?"scan":null;
  el("preview").hidden=!pic;if(pic)el("preview").src="/api/v1/atlas/asset/"+pic+"?t="+Date.now();
  const key=state.run+":"+completed.includes("reconstruct")+":"+completed.includes("align");
  if(!state.cloud){cloud=null;cloudKey="";}
  else if(cloudKey!==key&&requestedCloud!==key){
    requestedCloud=key;fetch("/api/v1/atlas/asset/cloud",{cache:"no-store"}).then(r=>{if(!r.ok)throw Error("Cloud unavailable");return r.json();}).then(j=>{if(requestedCloud===key){cloud=j;cloudKey=key;drawCloud();drawMap();}}).catch(e=>{localError=e.message;}).finally(()=>{if(requestedCloud===key)requestedCloud="";});
  }
  el("download").hidden=!completed.includes("align");
  el("cloud-label").textContent=cloud?(cloud.metric?"Metric anchor gate passed":"Unvalidated reconstruction; scale not verified")+" · "+cloud.points.length+" displayed points · Drag to orbit; scroll to zoom.":"No reconstruction yet.";
  const out=state.belief,b=out?.belief;el("belief-status").textContent=out?.status||"UNKNOWN";el("gap").textContent=b?b.gap_s.toFixed(2)+" s":"—";el("score").textContent=out?.candidates?.length?out.candidates[0].score.toFixed(3):"—";
  el("belief-info").textContent=out?JSON.stringify({reason:out.reason,mean:b?.mean,observations:b?.observations,candidates:out.candidates?.length,best:out.candidates?.[0],execution:out.plan_execution},null,2):"No fresh world belief.";
  drawCloud();drawMap();
}
async function poll(){
  if(!pending){try{const r=await fetch("/api/v1/atlas/status",{cache:"no-store"});if(!r.ok)throw Error("Status unavailable");state=await r.json();render();}catch(e){el("error").textContent=String(e);}}
  setTimeout(poll,350);
}
window.addEventListener("resize",()=>{drawCloud();drawMap();});poll();
