import {ManualRecovery,acceptedInstruction} from "./execution.js";
import {cameraGizmo,inMap,handlePoint,headingAt,validPlanningGrid,gridCellAt,validOccupancySurface} from "./pose.js";
import {SelfEnroll,ExperimentRecorder,worldReadiness,shouldAutoEnroll} from "./session.js";
import {recoveryView,renderRecovery} from "./recovery.js";
import {Api,Store,Registry,gates,stageLabel,checkedScene,evidenceMode} from "./core.js";
import {Scene} from "./scene.js";
import {Evidence} from "./evidence.js";
import {sceneImport,observe,targetSelection} from "./workspaces.js";
const el=id=>document.getElementById(id),api=new Api(),store=new Store(api),registry=new Registry().register(sceneImport).register(observe).register(targetSelection);
let mode=null,lastCloud=undefined,lastRun=undefined,savedKey="",actionKey="",graphicsError="";
const scene=new Scene(el("world"),msg=>{graphicsError=msg;queueMicrotask(render);}),evidence=new Evidence(el,api,onPipeline);
const sourceScene=new Scene(el("source-world"),msg=>{el("source-cloud-state").textContent=msg||"Imported";});sourceScene.configure({grid:false,solid:false,points:true,cameras:false});
const selfEnroll=new SelfEnroll(),recorder=new ExperimentRecorder(el),execution=new ManualRecovery((kind,data)=>recorder.event(kind,data));let gridAttempt=null,lastTargetRef=null,announcedCandidate=false,hadLiveRun=false;
let placement={confirmed:false,draft:null,editing:false},latest=null,autoWorld=false,lastCue="",lastSpatial="",dragPose=null;
let walkingStart=null,chooseWalking=false;
let autoEnrollRun=null;
function startCamera(){autoWorld=placement.confirmed;return store.run(async()=>{const p=await api.state();await api.pipeline("start",{epoch:p.epoch,source:"webcam",camera:number("camera",0,20),device:el("device").value,stationary:!!placement.confirmed,independent_preview:true});return api.status();});}
scene.onDraw=canvas=>recorder.replay.captureMap(canvas,store.state.belief?.frame_id);
function placeValid(p){return !!p&&gridCellAt(store.cloud?.planning_grid,[p.x,p.y])!==null;}
function cue(message,speak=true){el("operator-cue").textContent=message;el("operator-cue").hidden=!message;if(message&&message!==lastCue&&speak&&el("voice").checked&&window.speechSynthesis){speechSynthesis.cancel();speechSynthesis.speak(new SpeechSynthesisUtterance(message));}lastCue=message;}
function drawPlacement(){const p=placement.draft;if(p&&store.cloud){scene.setLayer("camera-placement",cameraGizmo(p));el("heading-value").textContent="Heading "+Math.round(p.yaw_deg)+"°";}else scene.removeLayer("camera-placement");const valid=placeValid(p),clear=valid&&gridCellAt(store.cloud?.planning_grid,[p.x,p.y])===3;el("confirm-pose").disabled=!valid;el("placement-state").textContent=chooseWalking?"Click a clear walking cell":walkingStart?"Separate walking start set":clear?"Camera XY is walkable":valid?(gridCellAt(store.cloud?.planning_grid,[p.x,p.y])===2?"Clearance margin · nearby start resolved if possible":"Camera XY allowed · set walking start for translation"):"Click camera location";el("choose-walk-start").setAttribute("aria-pressed",String(chooseWalking));el("clear-walk-start").disabled=!walkingStart;if(walkingStart){const [x,y]=walkingStart;scene.setLayer("walking-start",{positions:new Float32Array([x-.12,y,.07,x+.12,y,.07,x,y-.12,.07,x,y+.12,.07]),colors:new Float32Array(Array(4).fill([.4,.8,.69]).flat())});}else scene.removeLayer("walking-start");}
function editPlacement(on){placement.editing=on;scene.edit(on);el("placement").hidden=!on;dragPose=null;if(on)scene.orient(true);scene.configure({solid:!on&&el("solid").checked});}
function adjustPose(){const p=placement.draft;if(!p)return;p.height=Number(el("pose-height").value);p.pitch_deg=Number(el("pose-pitch").value);p.hfov_deg=Number(el("pose-fov").value);el("height-value").textContent=p.height.toFixed(2)+" m";el("pitch-value").textContent=p.pitch_deg+"°";el("fov-value").textContent=p.hfov_deg+"°";drawPlacement();}
const mapCanvas=el("world");
el("place-camera").onclick=()=>{if(!validPlanningGrid(store.cloud?.planning_grid,store.cloud?.map_id)||store.state.busy||store.pending)return;placement.confirmed=false;autoWorld=false;editPlacement(true);drawPlacement();render();};
mapCanvas.addEventListener("pointerdown",e=>{if(!placement.editing||e.button!==0||e.altKey)return;const xy=scene.ground(e.clientX,e.clientY),bounds=store.cloud?.display_geometry?.map_bounds;if(!inMap(xy,bounds))return;if(chooseWalking){if(gridCellAt(store.cloud?.planning_grid,xy)===3){walkingStart=xy;chooseWalking=false;drawPlacement();}return;}mapCanvas.setPointerCapture(e.pointerId);const p=placement.draft,h=p&&handlePoint(p);if(h&&Math.hypot(xy[0]-h[0],xy[1]-h[1])<.24){dragPose="rotate";}else{dragPose="move";placement.draft={x:xy[0],y:xy[1],yaw_deg:p?.yaw_deg??0,height:p?.height??1,pitch_deg:p?.pitch_deg??10,hfov_deg:p?.hfov_deg??75};}adjustPose();});
mapCanvas.addEventListener("pointermove",e=>{if(!placement.editing||!dragPose||!placement.draft)return;const xy=scene.ground(e.clientX,e.clientY),p=placement.draft;if(!xy)return;if(dragPose==="rotate"){if(Math.hypot(xy[0]-p.x,xy[1]-p.y)>.05)p.yaw_deg=headingAt(p,xy);}else if(inMap(xy,store.cloud?.display_geometry?.map_bounds)){p.x=xy[0];p.y=xy[1];}drawPlacement();});
for(const id of ["pointerup","pointercancel","lostpointercapture"])mapCanvas.addEventListener(id,()=>dragPose=null);
for(const id of ["pose-height","pose-pitch","pose-fov"])el(id).oninput=adjustPose;
el("choose-walk-start").onclick=()=>{chooseWalking=!chooseWalking;drawPlacement();};el("clear-walk-start").onclick=()=>{walkingStart=null;chooseWalking=false;drawPlacement();};
el("cancel-pose").onclick=()=>{editPlacement(false);placement.draft=null;placement.confirmed=false;walkingStart=null;chooseWalking=false;drawPlacement();render();};
el("confirm-pose").onclick=async()=>{
 if(!placeValid(placement.draft)||store.state.busy||store.pending)return;
 if(["starting","running","stopping"].includes(store.state.pipeline_status)){
  const ok=await store.run(async()=>{const s=await api.state(),p=s.pipeline;if(p?.status!=="running")throw Error("Wait for the camera to be running before confirming pose");
   if(execution.moving&&!execution.context(p))throw Error("Recovery camera or target changed");
   const arrived=!p.stationary?await api.pipeline("stationary",{run_id:p.run_id,epoch:s.epoch,stationary:true}):s;
   if(execution.moving&&!execution.arrive(arrived.pipeline,placement.draft,performance.now()))execution.cancel("arrival_not_confirmed");
   return api.status();});
  if(!ok)return;
 }
 chooseWalking=false;placement.confirmed=true;autoWorld=true;editPlacement(false);recorder.event("pose_confirmed",{map_id:store.cloud?.map_id,placement:{...placement.draft},walking_start_xy:walkingStart,target_height_cm:el("target-height").valueAsNumber,feet_proxy:el("feet-proxy").checked});cue(execution.awaiting?"Arrival confirmed. Keep the camera still; looking for the enrolled target.":"Pose set. Stand alone in view for automatic enrollment.");render();
 if(!["starting","running","stopping"].includes(store.state.pipeline_status)){const ok=await startCamera();if(!ok)cue("Camera could not start. Check the error and retry.");}
};
function readiness(s=latest){return worldReadiness({online:store.online,pending:store.pending,status:store.state,cloud:store.cloud,placement,pipeline:s?.pipeline,feetProxy:el("feet-proxy").checked,targetHeight:el("target-height").valueAsNumber});}
function eligibleWorld(s=latest){return !execution.moving&&(!execution.awaiting||s?.pipeline?.t_capture_ns>execution.active.arrival_ns)&&readiness(s).ready&&validPlanningGrid(store.cloud?.planning_grid,store.cloud?.map_id);}
function showReadiness(s=latest){el("trial-status").textContent=store.error||store.state.error||readiness(s).message;}
function startWorld(s=latest){if(!eligibleWorld(s))return;autoWorld=false;const p=s.pipeline,body={task:"demo_track",scene_run:store.state.run,map_id:store.cloud.map_id,grid_id:store.cloud.planning_grid.grid_id,run_id:p.run_id,epoch:s.epoch,placement:{...placement.draft},walking_start_xy:walkingStart,target_height_cm:el("target-height").valueAsNumber,target_width_cm:el("target-width").valueAsNumber,feet_proxy:el("feet-proxy").checked};recorder.event("world_start",body);store.run(()=>api.action(body)).then(ok=>{if(!ok)cue("Spatial tracking failed. Check the status above the camera.");});}
function enroll(candidate){if(store.pending||store.state.busy||execution.active)return;evidence.invalidateSelection();recorder.event("enroll_requested",candidate);store.run(async()=>{await api.pipeline("enroll",candidate);return api.status();}).then(ok=>{if(ok){evidence.setMode("live");autoWorld=placement.confirmed;cue("Target enrolled. Waiting for spatial tracking.");}else cue("Enrollment failed. Try again.");recorder.event("enroll_result",{ok});});}
function onPipeline(s){
 latest=s;const p=s.pipeline||{},running=p.status==="running";if(running)hadLiveRun=true;
 if(!store.pending)execution.observe(p,performance.now());
 if(p.reference_token&&p.reference_token!==lastTargetRef){lastTargetRef=p.reference_token;}
 el("self-enroll").disabled=!running||store.pending||store.state.busy||!!execution.active;el("self-enroll").hidden=!running||!!p.reference_token||!!selfEnroll.until;el("stationary").disabled=!running||store.pending;
 el("stationary").textContent=p.stationary?"Declare moving":execution.moving?"Confirm arrival on map":"Camera stationary";el("start-world").disabled=!eligibleWorld(s);el("start-world").hidden=!eligibleWorld(s)||autoWorld;el("feet-proxy").disabled=el("target-height").disabled=el("target-width").disabled=store.state.busy&&store.state.stage==="track";showReadiness(s);
 if(!running){selfEnroll.cancel();if(!["starting","stopping"].includes(p.status)){autoWorld=false;autoEnrollRun=null;cue("");}}
 if(!execution.active&&shouldAutoEnroll({pipeline:p,confirmed:placement.confirmed,armed:autoWorld,attemptedRun:autoEnrollRun,pending:store.pending,busy:store.state.busy})){autoEnrollRun=p.run_id;selfEnroll.arm(performance.now());recorder.event("auto_enroll_armed",{run_id:p.run_id});cue("Stand alone facing the camera. Enrolling automatically.");}
 const auto=store.pending||execution.active?{}:selfEnroll.step(s,performance.now());if(auto.message)cue(auto.message,!/^Face the camera ·|^Hold still ·/.test(auto.message));if(auto.candidate)enroll(auto.candidate);
 if(autoWorld&&eligibleWorld(s))startWorld(s);
 
 recorder.event("sample",{epoch:s.epoch,pipeline:p,scene_run:store.state.run,pose:store.state.pose,belief:store.state.belief,publication:store.state.publication,ui:{camera_mode:evidence.mode,cue:lastCue,placement:placement.draft?{...placement.draft}:null,display_policy:"live_only",execution:execution.active?{id:execution.active.id,phase:execution.active.phase}:null,map_focus:el("workspace").classList.contains("map-focus"),rendered_layers:[...scene.layers.keys()],recovery_detail:el("recovery-detail").textContent}});
 if(recorder.active)recorder.render();
}
el("cancel-selection").onclick=()=>{selfEnroll.cancel();evidence.setMode("live");cue("");};
el("self-enroll").onclick=()=>{if(execution.active)return;autoWorld=placement.confirmed;autoEnrollRun=latest?.pipeline?.run_id??null;if(selfEnroll.until){selfEnroll.cancel();cue("Enrollment cancelled");return;}evidence.setMode("live");selfEnroll.arm(performance.now());cue("Self enrollment armed. Stand alone facing the camera.");recorder.event("self_enroll_armed",{});};
el("stationary").onclick=()=>{
 const p=latest?.pipeline;if(!p?.run_id||store.pending||!store.online)return;
 if(execution.moving){cue("Set the camera down, then choose Place at proposed viewpoint and confirm actual pose.");return;}
 const stationary=!p.stationary;
 if(execution.awaiting)execution.cancel("operator_declared_moving_again");
 const displayed=recoveryView(store.state,store.cloud,store.online);
 const hadProposal=!stationary&&displayed.layers.some(l=>l.id==="candidate-heading");
 store.run(async()=>{
  const current=await api.state();if(current.pipeline?.run_id!==p.run_id||current.pipeline.stationary!==p.stationary)throw Error("Camera changed");
  // Revalidate the live server proposal immediately before declaring departure.
  const fresh=await api.status(),view=recoveryView(fresh,store.cloud,true);
  const instruction=stationary?null:acceptedInstruction(fresh,store.cloud,view,current.pipeline);
  if(hadProposal&&!instruction)throw Error("Proposal expired or identity changed; check the latest map and retry");
  const changed=await api.pipeline("stationary",{run_id:p.run_id,epoch:current.epoch,stationary});
  if(!stationary){
   selfEnroll.cancel();autoWorld=false;placement.confirmed=false;placement.draft=null;walkingStart=null;chooseWalking=false;drawPlacement();
   if(instruction&&execution.begin(instruction,changed.pipeline,performance.now())){evidence.setMode("live");scene.orient(true);cue("Follow the green accepted route. Set down the camera at the destination, then confirm actual pose.");}
   else cue("Camera moving. Reposition and set a new pose.");
  }else {autoWorld=placement.confirmed;cue("Camera stationary declared; confirm the actual map pose.");}
  recorder.event("stationarity",{stationary,stationarity_changed_ns:changed.pipeline?.stationarity_changed_ns??null});
  return api.status();
 });
};
el("cancel-execution").onclick=()=>{execution.cancel("operator_cancelled");autoWorld=false;cue("Recovery cancelled. Set and confirm the actual camera pose before tracking.");render();};

el("start-world").onclick=()=>startWorld();el("feet-proxy").onchange=()=>{autoWorld=placement.confirmed;el("start-world").disabled=!eligibleWorld();showReadiness();};
el("target-height").oninput=()=>{autoWorld=placement.confirmed;showReadiness();};
el("source-fit").onclick=()=>sourceScene.fit();
el("prepare-map").onclick=()=>{if(!store.pending&&!store.state.busy&&store.cloud?.demo)act({task:"demo_grid",scene_run:store.state.run});};
el("use-viewpoint").onclick=()=>{const q=execution.candidate,p=latest?.pipeline;if(!q||store.state.busy||p?.stationary!==false||gridCellAt(store.cloud?.planning_grid,q.xy)===null)return;walkingStart=null;chooseWalking=false;placement.confirmed=false;autoWorld=false;placement.draft={x:q.xy[0],y:q.xy[1],yaw_deg:q.yaw_rad*180/Math.PI,height:Number(el("pose-height").value),pitch_deg:Number(el("pose-pitch").value),hfov_deg:Number(el("pose-fov").value)};editPlacement(true);drawPlacement();cue("Proposed viewpoint selected. Confirm actual placement after moving.");render();};
el("record-data").onclick=()=>recorder.start(false);el("record-screen").onclick=()=>recorder.start(true);el("record-stop-screen").onclick=()=>recorder.stopScreen();el("record-stop").onclick=()=>recorder.stop();el("record-export").onclick=()=>recorder.exportAll();el("record-clear").onclick=()=>recorder.clear();recorder.render();

function number(id,min,max){const n=el(id).valueAsNumber;if(!Number.isInteger(n)||n<min||n>max)throw Error("Invalid "+id);return n;}
const allow=()=>gates(store.online?store.state:{},store.pending),act=body=>store.run(()=>api.action(body));
function actions(items){const key=JSON.stringify(items.map(({label,enabled,primary,stop})=>({label,enabled,primary,stop})));if(actionKey!==key){actionKey=key;el("actions").replaceChildren(...items.map(i=>{const b=document.createElement("button");b.textContent=i.label;b.className=i.primary?"primary":i.stop?"stop":"";b.disabled=!i.enabled;return b;}));}Array.from(el("actions").children).forEach((b,i)=>b.onclick=items[i].run);}
const choose=()=>{if(allow().import)el("file").click();};
function importFile(file){if(!allow().import)return;store.run(async()=>{checkedScene(file);return api.importScene(store.state.run,file);});}
el("file").onchange=()=>{const f=el("file").files?.[0];el("file").value="";if(f)importFile(f);};el("choose").onclick=choose;
const drop=el("drop-zone");drop.ondragover=e=>{e.preventDefault();if(allow().import)drop.classList.add("dragover");};drop.ondragleave=()=>drop.classList.remove("dragover");drop.ondrop=e=>{e.preventDefault();drop.classList.remove("dragover");const f=e.dataTransfer.files?.[0];if(f)importFile(f);};
el("load").onclick=()=>{if(allow().load&&el("saved").value)act({task:"load",run:el("saved").value});};el("saved").onchange=render;
function toggle(b,s,force){const on=force??el(s).hidden;el(s).hidden=!on;el(b).setAttribute("aria-expanded",String(on));}
el("settings-toggle").onclick=()=>toggle("settings-toggle","settings");el("settings-close").onclick=()=>toggle("settings-toggle","settings",false);el("layers-toggle").onclick=()=>toggle("layers-toggle","layers");document.addEventListener("keydown",e=>{if(e.key==="Escape"&&!el("settings").hidden){toggle("settings-toggle","settings",false);el("settings-toggle").focus();}});
function setMapFocus(on){const w=el("workspace"),button=el("expand-map");w.classList.toggle("map-focus",on);button.setAttribute("aria-pressed",String(on));button.textContent=on?"Restore layout":"Expand map";recorder.event("map_focus",{expanded:on});scene.schedule();sourceScene.schedule();}
el("expand-map").onclick=()=>setMapFocus(!el("workspace").classList.contains("map-focus"));document.addEventListener("keydown",e=>{if(e.key==="Escape"&&el("workspace").classList.contains("map-focus")){setMapFocus(false);el("expand-map").focus();}});
el("fit").onclick=()=>scene.fit();el("top").onclick=()=>scene.orient(true);el("orbit").onclick=()=>scene.orient(false);for(const id of ["solid","occupancy-variant","points","cameras","density","size"])el(id).oninput=()=>{scene.configure({solid:!placement.editing&&el("solid").checked,occupancy:el("occupancy-variant").value,points:el("points").checked,cameras:el("cameras").checked,density:Number(el("density").value),size:Number(el("size").value)});render();};
const splitter=el("splitter"),workspace=el("workspace");let split=.34,drag=false;function setSplit(x){split=Math.max(.28,Math.min(.72,x));workspace.style.setProperty("--split","minmax(0,"+split*100+"fr) 8px minmax(0,"+(1-split)*45+"fr) minmax(0,"+(1-split)*55+"fr)");splitter.setAttribute("aria-valuenow",String(Math.round(split*100)));}setSplit(.34);splitter.onpointerdown=e=>{drag=true;splitter.setPointerCapture(e.pointerId);};splitter.onpointermove=e=>{if(drag){const r=workspace.getBoundingClientRect();setSplit((e.clientX-r.left)/r.width);}};for(const ev of ["pointerup","pointercancel","lostpointercapture"])splitter.addEventListener(ev,()=>drag=false);splitter.onkeydown=e=>{if(["ArrowLeft","ArrowRight"].includes(e.key)){e.preventDefault();setSplit(split+(e.key==="ArrowLeft"?-.03:.03));}};
function renderEvidence(s){
  const next=evidenceMode(s,store.online);
  if(next!==mode){evidence.leave();mode=next;}
  if(mode!=="live"){if(hadLiveRun&&store.online){hadLiveRun=false;execution.cancel("camera_stopped");placement.confirmed=false;placement.draft=null;autoWorld=false;autoEnrollRun=null;drawPlacement();}selfEnroll.cancel();el("self-enroll").disabled=true;el("stationary").disabled=true;el("start-world").disabled=true;cue("");}
  if(mode==="live"){evidence.live().then(()=>{if(mode==="live"&&!recoveryView(store.state,store.cloud,store.online).target)el("target").textContent=evidence.targetLabel;});return;}
  evidence.empty(mode==="offline"?"Disconnected":"Camera off",mode==="offline"?"Reconnect to the local server.":"Start camera to observe.");
  el("source-state").textContent=mode==="offline"?"Offline":"Off";el("source-caption").textContent="No live image";el("camera-evidence").textContent="—";
}
function render(){
  const s=store.state,c=store.cloud,a=allow();
  if(!store.online&&execution.active)execution.cancel("server_disconnected");
  if(!store.pending&&store.online&&execution.active&&!["starting","running","stopping"].includes(s.pipeline_status))execution.cancel("camera_stopped");
  const wasRecording=recorder.active;
  recorder.syncCamera(s.pipeline_status,store.online,{scene_run:s.run,camera_run:s.pipeline_run_id??null,map_id:c?.map_id,placement:placement.draft,target_height_cm:el("target-height").valueAsNumber});
  if(!wasRecording&&recorder.active)scene.schedule();
  if(s.run!==lastRun){lastRun=s.run;el("camera").value=s.camera??0;}
  el("connection").dataset.online=String(store.online);el("connection").textContent=store.online?"Local":"Offline";
  el("scene-name").textContent=s.run?(s.completed?.includes("import_scene")?"Imported ":"Scene ")+s.run.slice(0,8):"No scene";
  el("status").textContent=store.pending?"Working…":stageLabel(s);
  el("error").textContent=store.error||s.error||graphicsError||"";el("error").hidden=!el("error").textContent;
  const saved=s.saved||[],key=JSON.stringify(saved);
  if(savedKey!==key){const prev=el("saved").value;savedKey=key;el("saved").replaceChildren(new Option("Saved scenes",""),...saved.filter(v=>v.run&&v.completed?.some(stage=>["import_scene","reconstruct"].includes(stage))).map(v=>new Option(v.run.slice(0,8)+(v.completed.includes("import_scene")?" · imported":""),v.run)));if(saved.some(v=>v.run===prev))el("saved").value=prev;}
  el("load").disabled=!a.load||!el("saved").value;el("saved").disabled=!a.load;el("choose").disabled=!a.import;
  if(c!==lastCloud){lastCloud=c;scene.setCloud(c);sourceScene.setCloud(c?{...c,display_geometry:null,planning_grid:null,occupancy_surface:null}:null);placement={confirmed:false,draft:null,editing:false};walkingStart=null;chooseWalking=false;execution.cancel("scene_changed");editPlacement(false);autoWorld=false;const surface=validOccupancySurface(c?.occupancy_surface,c?.planning_grid);el("solid").checked=surface;el("solid").disabled=!surface;el("occupancy-variant").value="cutaway";el("points").checked=!!c&&!c.demo;scene.configure({solid:surface,occupancy:"cutaway",points:el("points").checked,cameras:el("cameras").checked});if(c?.demo)scene.orient(true);}
  const mapReady=validPlanningGrid(c?.planning_grid,c?.map_id),surfaceReady=validOccupancySurface(c?.occupancy_surface,c?.planning_grid);el("map-legend").hidden=!mapReady;
  el("source-world-empty").hidden=!(!c?.points?.length);el("source-cloud-state").textContent=c?"Imported":"No scene";el("source-cloud-caption").textContent=c?c.points.length.toLocaleString()+" source preview points":"Source geometry";
  el("prepare-map").hidden=!c?.demo||(mapReady&&surfaceReady);el("prepare-map").disabled=store.pending||s.busy||["starting","running","stopping"].includes(s.pipeline_status)||!s.runtime?.atlas?.configured;
  if(c?.demo&&(!mapReady||!surfaceReady)&&gridAttempt!==s.run&&store.online&&!el("prepare-map").disabled){gridAttempt=s.run;queueMicrotask(()=>{if(store.state.run===gridAttempt&&!store.pending&&!store.state.busy)act({task:"demo_grid",scene_run:gridAttempt});});}
  el("confirm-pose").textContent=["starting","running","stopping"].includes(s.pipeline_status)?"Confirm pose & track":"Start demo";
  el("place-camera").disabled=!mapReady||!c?.demo||!c?.display_geometry?.map_bounds||store.pending||s.busy;
  const ready=!!c?.points?.length&&!graphicsError;
  el("world-empty").hidden=ready;el("world-tools").hidden=!ready;el("layers-toggle").disabled=!ready;
  el("choose").hidden=!!graphicsError||!!store.pending||!!s.busy;
  el("world-title").textContent=graphicsError?"Graphics unavailable":store.pending||store.loading?"Loading scene…":c?"No valid geometry":"Import a scene";
  el("world-text").textContent=graphicsError?"See diagnostics.":store.pending||store.loading?"":c?"The scene preview contains no points.":"Drop a Peekabot scene package here.";
  el("metric").textContent=c?(c.demo===true?"Estimated scene":c.metric===true?"Metric validated":"Scale unvalidated")+(store.online?"":" · cached"):"No scene";
  el("metric").style.color=c&&c.metric!==true?"var(--warn)":"";
  el("world-caption").textContent=mapReady?"Atlas "+(surfaceReady&&el("solid").checked&&!placement.editing?(el("occupancy-variant").value==="full"?"full occupancy + ":"3D cutaway + "):"")+"floor grid · "+c.planning_grid.resolution.toFixed(2)+" m cells":c?.demo?"Preparing planning representation":c?"Legacy scene":"No planning map";
  const surfaceError=surfaceReady&&c.occupancy_surface[el("occupancy-variant").value]?.error;el("world-note").textContent=surfaceError||(!surfaceReady&&mapReady?"3D occupancy export pending":placement.editing?"Floor view for camera placement":surfaceReady&&el("solid").checked&&el("occupancy-variant").value==="cutaway"?"Cutaway: voxel centers 0.12–1.50 m":"");
  // A verified pose must come from the server. An assumed demo pose must not
  // be labeled as measured. No invented target or recovery states.
  const spatial=recoveryView(s,c,store.online);
  el("pose").textContent=s.pose_current?spatial.pose:placement.confirmed?"Assumed · ready":"Unlocalized";
  el("target").textContent=spatial.target||(mode==="live"?evidence.targetLabel:"—");
  el("recovery").textContent=spatial.recovery;
  const previousExecutionResult=execution.result;
  if(!store.pending&&store.online)execution.world(s,c,spatial,performance.now());
  const executionCompleted=execution.result!==previousExecutionResult&&execution.result?.success;
  const shown=execution.moving?{...spatial,layers:execution.layers,detail:execution.label(performance.now()),recovery:"Executing accepted route"}:spatial;
  if(execution.active){el("recovery").textContent=execution.moving?"Executing route":"Awaiting reacquisition";if(execution.moving)el("pose").textContent="Moving · unknown";}
  renderRecovery(scene,shown);
  el("recovery-key").hidden=!shown.layers.some(l=>["candidate-path","candidate-heading","search-region","forecast"].includes(l.id));
  el("recovery-detail").textContent=shown.detail||"";
  el("execution-status").textContent=execution.label(performance.now());el("execution-status").hidden=!el("execution-status").textContent;
  el("execution-key").hidden=!execution.moving;el("cancel-execution").hidden=!execution.active;el("cancel-execution").disabled=store.pending;
  if(execution.awaiting)el("recovery-detail").textContent=execution.label(performance.now());
  if(!execution.active&&s.belief?.status==="OBSERVED"&&s.belief.ground_measurement?.method)el("recovery-detail").textContent="Observed via "+s.belief.ground_measurement.method.replaceAll("_"," ");
  el("motion-detail").textContent=spatial.motionDetail||"";el("motion-key").hidden=!spatial.motionDetail&&!shown.layers.some(l=>l.id==="motion-trail");
  const blocker=shown.layers.find(l=>l.id==="occluding-voxel");if(blocker&&c)sourceScene.setLayer("occluding-voxel",blocker);else sourceScene.removeLayer("occluding-voxel");
  el("occlusion").textContent=shown.occlusion||"—";el("use-viewpoint").disabled=!execution.candidate||s.busy||store.pending||!store.online||latest?.pipeline?.stationary!==false;

  const now=s.belief?.status==="OBSERVED"&&spatial.target==="Observed"?"observed":s.belief?.status==="PREDICTED"&&spatial.target?"predicted":"unknown";
  if(!execution.active&&now!==lastSpatial&&mode==="live"){if(now==="observed")cue(lastSpatial==="predicted"?"Target reacquired":"Spatial tracking ready. Walk behind the obstacle.");else if(now==="predicted")cue("Target lost. Estimating search region.");else if(lastSpatial==="predicted")cue("Live estimate expired. Replay available after stopping.");}
  if(now!=="predicted")announcedCandidate=false;else if(!execution.active&&s.belief?.candidates?.length&&!announcedCandidate){announcedCandidate=true;cue("Recovery viewpoint available. Check the proposed path before moving.");}
  if(executionCompleted)cue(execution.result.message);
  lastSpatial=now;
  el("runtime").textContent=s.runtime?.atlas?.configured?"Atlas connected":"Atlas runtime unavailable";el("log").textContent=[...(c?.reconstruction?.warnings||[]),s.log||""].filter(Boolean).join("\n");
  showReadiness();renderEvidence(s);
  const r=registry.collect({el,api,store,scene,evidence,placement,mode,allow:a,act,choose,number,startCamera,execution});
  actions(r.actions);el("integration").textContent=r.notes.join(" ");el("integration").hidden=!r.notes.length;
}
el("live").onclick=event=>{
  if(!store.online||store.pending||mode!=="live"||execution.active)return;
  const selection=evidence.selection(event);if(!selection)return;
  enroll(selection);
};
store.subscribe(render);render();(async function poll(){await store.poll();setTimeout(poll,store.state.busy&&store.state.stage==="track"?250:600);})();window.addEventListener("pagehide",()=>{execution.cancel("page_closed");evidence.reset();recorder.stop("Page closed");});window.addEventListener("beforeunload",e=>{if(recorder.active||recorder.pending||recorder.replay.busy||recorder.exporting||recorder.recordings.size){e.preventDefault();e.returnValue="";}});
