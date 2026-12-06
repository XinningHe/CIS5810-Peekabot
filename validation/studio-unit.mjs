import assert from "node:assert/strict";import{readFile}from"node:fs/promises";
const urls=new Map();async function moduleURL(name){if(urls.has(name))return urls.get(name);let s=await readFile(new URL("../peekabot/web/static/studio/"+name,import.meta.url),"utf8");for(const m of [...s.matchAll(/from "\.\/([^"]+)"/g)])s=s.replace(m[0],`from "${await moduleURL(m[1])}"`);const url="data:text/javascript;base64,"+Buffer.from(s).toString("base64");urls.set(name,url);return url;}const load=async name=>import(await moduleURL(name));
const {gates,artifactKey,checkedScene,Store,Registry,evidenceMode}=await load("core.js"),{bounds,basis,view,projection,cameraLines}=await load("scene.js"),{sceneImport,observe}=await load("workspaces.js");
const s={run:"r",runtime:{atlas:{configured:true}},completed:[],pipeline_status:"off"};
assert.equal(gates(s).import,true);assert.equal(gates({...s,pipeline_status:"running"}).import,false);assert.equal(gates({...s,busy:true}).stop,true);assert.equal(gates(s,true).import,false);
assert.equal(artifactKey({...s,cloud:true}),null);assert.equal(artifactKey({...s,cloud:true,cloud_revision:"1"}),null);assert.equal(artifactKey({...s,cloud:true,completed:["import_scene"],cloud_revision:"1"}),"r:1");assert.equal(artifactKey({...s,cloud:true,cloud_revision:"1",busy:true,stage:"import_scene"}),null);
assert.equal(checkedScene({name:"room.ZIP",size:1}).size,1);assert.throws(()=>checkedScene({name:"room.mov",size:1}));assert.throws(()=>checkedScene({name:"room.zip",size:0}));assert.throws(()=>checkedScene({name:"room.zip",size:65*1024*1024}));
assert.equal(evidenceMode({...s,pipeline_status:"running"},true),"live");assert.equal(evidenceMode(s,true),"idle");assert.equal(evidenceMode(s,false),"offline");
assert.deepEqual(bounds([[0,0,0],[2,4,6]]).center,[1,2,3]);const b=basis(.4,.6);assert.ok(Math.abs(b.right.reduce((sum,x,i)=>sum+x*b.up[i],0))<1e-9);assert.ok(view([0,0,0],b).every(Number.isFinite));assert.ok(projection(1,.01,100).every(Number.isFinite));assert.equal(cameraLines({cameras:[[0,0,0],[1,0,0]],frames:[]}).positions.length,6);
const reg=new Registry().register(sceneImport).register(observe);assert.throws(()=>reg.register(sceneImport));
const ctx={store:{state:s,online:true,pending:false},allow:gates(s),el:()=>({value:"auto"}),api:{},act(){},choose(){},number(){}};
assert.deepEqual(reg.collect(ctx).actions.map(x=>x.label),["Import scene","Preview camera"]);
let resolve;const st=new Store({cloud:()=>new Promise(r=>resolve=r),status:async()=>s});st.accept({...s,cloud:true,completed:["import_scene"],cloud_revision:"1"});st.accept(s);resolve({points:[],colors:[]});await Promise.resolve();await Promise.resolve();assert.equal(st.cloud,null);
console.log("PASS: scene import gates, artifact identity, module composition, camera modes, view math, stale response");

const {enrollmentAt,imageTarget}=await load("target.js"),{recoveryView}=await load("recovery.js");
const shown={run_id:"run",epoch:"epoch",frame_token:"token",tracks:[{track_id:1,observed:true,bbox_xyxy:[0,0,50,50]},{track_id:2,observed:true,bbox_xyxy:[10,10,30,30]},{track_id:3,observed:false,bbox_xyxy:[14,14,16,16]}]};
assert.deepEqual(enrollmentAt(shown,15,15),{run_id:"run",epoch:"epoch",frame_token:"token",track_id:2});
assert.equal(enrollmentAt(shown,60,60),null);assert.equal(enrollmentAt(null,1,1),null);
assert.equal(imageTarget({pipeline:{status:"running",reference_token:"ref",frame_token:"f",frame_stale:true,identity:{status:"MATCH"}}}),"Awaiting evidence");
const world={metric:true,map_id:"m"},belief={schema:"atlas-belief/1",mode:"live",map_id:"m",status:"PREDICTED",prediction_phase:"search_only",belief:{mean:[1,2,0,0],ellipse95_m:[.5,.3],angle_rad:0},predicted_trajectory:[{xy:[1,2]},{xy:[2,3]}],candidates:[]};
const status={pose_current:true,pose:{map_id:"m"},pipeline_status:"running",busy:true,stage:"track",belief};
assert.equal(recoveryView(status,world,true).target,"Uncertain search");
assert.deepEqual(recoveryView(status,world,true).layers.map(x=>x.id),["target-marker","uncertainty"]);
assert.equal(recoveryView({...status,belief:{...belief,prediction_phase:"short_term"}},world,true).layers.length,3);
assert.equal(recoveryView(status,{...world,metric:false,demo:true},true).layers.length,0);
assert.equal(recoveryView(status,{...world,map_id:"other"},true).layers.length,0);
assert.equal(recoveryView(status,world,false).layers.length,0);
console.log("PASS: exact enrollment, identity freshness, stabilized search-only display and metric/map gates");

const {groundAt,headingAt,solidMesh,planningMesh,validPlanningGrid,gridCellAt,voxelOutline}=await load("pose.js");
const {imagePoint,soleCandidate}=await load("target.js"),{SelfEnroll}=await load("session.js");
assert.deepEqual(groundAt({left:0,top:0,width:100,height:100},50,50,[2,3,0],5,{back:[0,0,1],right:[1,0,0],up:[0,1,0]}),[2,3]);
assert.equal(headingAt({x:0,y:0},[0,1]),90);
assert.equal(imagePoint({left:0,top:0,width:100,height:100},200,100,50,10),null);
const grid={schema:"atlas-planning-grid/1",map_id:"m",grid_id:"a".repeat(64),origin:[0,0,0],shape:[2,2],resolution:.2,rows:["03","12"]};
assert.equal(validPlanningGrid(grid,"m"),true);
assert.equal(gridCellAt(grid,[.1,.3]),3);
assert.equal(gridCellAt(grid,[.3,.1]),1);
assert.equal(planningMesh(grid,"m").positions.length,72);
assert.equal(planningMesh(grid,"other").positions.length,0);
const hit={kind:"mapped_occlusion_hypothesis",lower:[.2,0,.4],upper:[.4,.2,.6]};
assert.ok(voxelOutline(hit).positions.length>0);
const demoCloud={metric:false,demo:true,map_id:"m",planning_grid:grid};
const demoStatus={...status,pose:{map_id:"m",pose_kind:"operator_assumed_stationary"},belief:{...belief,estimated_demo:true,planning_grid_id:grid.grid_id,camera_pose_kind:"operator_assumed_stationary",occluder:hit}};
assert.ok(recoveryView(demoStatus,demoCloud,true).layers.some(l=>l.id==="occluding-voxel"));
assert.equal(recoveryView({...demoStatus,belief:{...demoStatus.belief,planning_grid_id:"wrong"}},demoCloud,true).layers.length,0);
const single={epoch:"e",pipeline:{status:"running",run_id:"r",frame_token:"a",tracks:[{observed:true,track_id:2,bbox_xyxy:[1,1,3,3]}]}};
assert.equal(soleCandidate(single).track_id,2);
assert.equal(soleCandidate({...single,pipeline:{...single.pipeline,tracks:[...single.pipeline.tracks,...single.pipeline.tracks]}}),null);
const se=new SelfEnroll();se.arm(100);assert.equal(se.step(single,500).candidate,undefined);assert.equal(se.step(single,5100).candidate,undefined);assert.equal(se.step(single,5200).candidate,undefined);assert.equal(se.step({...single,pipeline:{...single.pipeline,frame_token:"b"}},5500).candidate,undefined);assert.equal(se.step({...single,pipeline:{...single.pipeline,frame_token:"c"}},6000).candidate.track_id,2);
console.log("PASS: exact map cells and map identity, voxel blocker, placement ray, letterbox selection, timed enrollment");

const {worldReadiness}=await load("session.js");
const ready={online:true,pending:false,status:{},cloud:demoCloud,placement:{confirmed:true},pipeline:{status:"running",stationary:true,reference_token:"r",frame_token:"f"},feetProxy:true};
assert.equal(worldReadiness(ready).ready,true);
assert.equal(worldReadiness({...ready,placement:{confirmed:false}}).ready,false);
assert.equal(worldReadiness({...ready,pipeline:{...ready.pipeline,stationary:false}}).message,"Confirm camera is stationary");
assert.equal(worldReadiness({...ready,feetProxy:false}).ready,false);
assert.equal(worldReadiness({...ready,status:{busy:true,stage:"track",pose_current:true,belief:{reason:"footpoint_proxy_not_enabled_or_clipped"}}}).message,"Stand back · full body and feet must be visible");
assert.match(worldReadiness({...ready,status:{busy:true,stage:"track",pose_current:true,belief:{status:"OBSERVED"}}}).message,/Spatial tracking ready/);
console.log("PASS: world prerequisites and visible readiness");

const {validOccupancySurface,occupiedSurfaceMesh}=await load("pose.js");
const surface={schema:"atlas-occupied-surface/1",map_id:"m",grid_id:grid.grid_id,origin:[0,0,0],resolution:.2,shape:[2,2,3],cutaway:{rects:[[2,1,2,0,0,2]]},full:{rects:[[2,1,2,0,0,2]]}};
assert.equal(validOccupancySurface(surface,grid),true);
const face=occupiedSurfaceMesh(surface,grid);
assert.equal(face.positions.length,18);
assert.ok(Array.from(face.positions).filter((_,i)=>i%3===2).every(v=>Math.abs(v-.4)<1e-6));
assert.equal(occupiedSurfaceMesh({...surface,grid_id:"wrong"},grid).positions.length,0);
console.log("PASS: original voxel surface coordinates and grid identity");

const newDemo={...demoStatus,belief:{...demoStatus.belief,search_region:{schema:"atlas-search-region/1",runs:[[0,1,2]],area_m2:.04,supported_prior_mass:.5},planning_reason:"Positive visibility gain",candidates:[{xy:[.1,.3],path_xy:[[.1,.3]],yaw_rad:0,score:.3,action:"rotate",length_m:0,arrival_s:.5,visibility_gain:.35}]}};
const searchView=recoveryView(newDemo,demoCloud,true);
assert.equal(searchView.recovery,"Rotate in place");
assert.ok(searchView.layers.some(l=>l.id==="search-region"));
assert.ok(!searchView.layers.some(l=>l.id==="uncertainty"));
assert.match(searchView.detail,/35 pp visibility/);
console.log("PASS: conditional search region and advisory action details");

const unsupported=recoveryView({...newDemo,belief:{...newDemo.belief,search_policy:"map_conditioned",search_region:null,candidates:[]}},demoCloud,true);
assert.ok(!unsupported.layers.some(l=>l.id==="uncertainty"));
assert.match(unsupported.detail,/No map-supported target region/);

const {demoPresentation}=await load("recovery.js");
assert.equal(worldReadiness({...ready,feetProxy:false,targetHeight:184}).ready,true);
assert.equal(worldReadiness({...ready,targetHeight:90}).ready,false);
const snapshot={view:searchView,frame:7,candidate:newDemo.belief.candidates[0]};
const noLive=demoPresentation(snapshot,{target:"Observed",layers:[]},false);
assert.equal(noLive.recovery,"Proposal pinned");
assert.equal(noLive.layers.length,searchView.layers.length);
const liveView=demoPresentation(snapshot,searchView,true);
assert.ok(liveView.layers.some(l=>l.id==="live-search-region"));
assert.ok(!liveView.layers.some(l=>l.id==="live-candidate-heading"));
assert.match(liveView.detail,/Pinned at frame 7/);
console.log("PASS: target height readiness and independently pinned/live display");

const {motionLayers}=await load("motion.js");
const motion={schema:"atlas-motion-diagnostics/1",observed:true,position_xy:[.1,.3],measurement_xy:[.2,.3],velocity_xy:[1,0],speed_m_s:1,forecasts:[{xy:[.6,.3],horizon_s:.5},{xy:[1.1,.3],horizon_s:1},{xy:[1.6,.3],horizon_s:1.5}],trail_segments:[[{xy:[0,.3]},{xy:[.1,.3]}],[{xy:[.3,.3]}]],latest_comparison:{xy:[.25,.3],observation_xy:[.2,.3],observation_ns:100},metrics:{"1.0":{mean_error_m:.12,samples:4}}};
const ml=motionLayers(motion,1.84,101);
assert.ok(ml.layers.some(l=>l.id==="person-locator"));
assert.ok(ml.layers.some(l=>l.id==="motion-forecast"));
assert.ok(ml.layers.some(l=>l.id==="forecast-error"));
assert.equal(ml.layers.find(l=>l.id==="motion-trail").positions.length,6);
assert.match(ml.detail,/0.12 m/);
const lost=motionLayers({...motion,observed:false},1.84,101);
assert.deepEqual(lost.layers.map(l=>l.id),["motion-trail"]);
assert.ok(!motionLayers(motion,1.84,600000101).layers.some(l=>l.id==="forecast-error"));
console.log("PASS: live person locator, bounded forecasts, timestamped error and trail gaps");

assert.match(worldReadiness({...ready,status:{busy:true,stage:"track",pose_current:true,belief:{reason:"no_usable_full_body_box"}}}).message,/box geometry/);

const {ExperimentRecorder}=await load("session.js");
const fakeNodes=new Map(),fakeEl=id=>{if(!fakeNodes.has(id))fakeNodes.set(id,{disabled:false,textContent:"",children:[],append(a){this.children.push(a)},replaceChildren(){this.children=[]}});return fakeNodes.get(id)};
const recording=new ExperimentRecorder(fakeEl),saved=[];recording.replay.start=()=>{};recording.replay.stop=()=>{};
const retain=recording.retain.bind(recording);recording.retain=(kind,blob,ext,id)=>{saved.push({kind,blob,ext,id});retain(kind,blob,ext,id)};
recording.syncCamera("starting",true,{scene_run:"demo"});
assert.equal(recording.active,true);
recording.event("enroll",{target:"t"});
recording.syncCamera("running",true);
recording.syncCamera("off",false);
assert.equal(recording.active,true);
recording.syncCamera("stopping",true);
recording.syncCamera("off",true);
assert.equal(recording.active,false);
assert.equal(saved.length,1);
const records=(await saved[0].blob.text()).trim().split("\n").map(JSON.parse);
assert.equal(records[0].data.origin,"automatic");
assert.ok(records.some(e=>e.kind==="enroll"));
assert.equal(records.at(-1).data.reason,"Camera session ended");
recording.syncCamera("starting",true);
recording.stop();
recording.syncCamera("running",true);
assert.equal(recording.active,false);
recording.syncCamera("off",true);
recording.syncCamera("starting",true);
assert.equal(recording.active,true);
recording.stop();
assert.equal(saved.length,3);
assert.equal(recording.files.length,3);assert.equal(recording.recordings.size,3);assert.equal(recording.receipt,null);
console.log("PASS: automatic recording lifecycle, disconnect, manual pause, and retained downloads");

const {shouldAutoEnroll}=await load("session.js");
const autoArgs={pipeline:{status:"running",run_id:"r"},confirmed:true,armed:true,pending:false,busy:false,attemptedRun:null};
assert.equal(shouldAutoEnroll(autoArgs),true);
assert.equal(shouldAutoEnroll({...autoArgs,attemptedRun:"r"}),false);
assert.equal(shouldAutoEnroll({...autoArgs,pipeline:{...autoArgs.pipeline,reference_token:"ref"}}),false);
assert.equal(shouldAutoEnroll({...autoArgs,confirmed:false}),false);
assert.equal(shouldAutoEnroll({...autoArgs,pending:true}),false);
console.log("PASS: automatic enrollment once per confirmed camera run");

// Recovery details distinguish body-height visibility and the adjusted walking start.
const shifted={...newDemo,belief:{...newDemo.belief,candidates:[{...newDemo.belief.candidates[0],action:"translate",start_resolution_offset_m:.04158,resolved_walking_start_xy:[.1,.2],visibility_heights_m:[.368,.736,1.104,1.472,1.748]}]}};
const shiftedView=recoveryView(shifted, demoCloud,true);
assert.ok(shiftedView.layers.some(l=>l.id==="resolved-start"));
assert.match(shiftedView.detail,/4.2 cm/);
console.log("PASS: resolved walking origin remains explicit");

const {strokeMesh,overlayStyle}=await load("scene.js");const sm=strokeMesh(new Float32Array([0,0,0,1,0,0]),new Float32Array([1,0,0,0,1,0]));assert.equal(sm.positions.length,18);assert.equal(sm.other.length,18);assert.equal(sm.side.length,6);assert.deepEqual(Array.from(sm.side),[1,-1,-1,-1,-1,1]);assert.ok(overlayStyle("candidate-path").width>overlayStyle("motion-trail").width);assert.equal(strokeMesh(new Float32Array(6),new Float32Array(6)).positions.length,0);
const fill=searchView.layers.find(l=>l.id==="search-fill");assert.equal(fill.primitive,"triangles");assert.equal(fill.positions.length,18);assert.ok(fill.opacity>0&&fill.opacity<1);assert.ok(liveView.layers.some(l=>l.id==="live-search-fill"));assert.ok(shiftedView.layers.some(l=>l.id==="candidate-start"));console.log("PASS: thick stroke geometry, exact region fill, and distinct route markers");

const {fitRect,replayCamera,REPLAY_FPS}=await load("replay.js");assert.deepEqual(fitRect(1920,1080,0,0,640,640),[0,140,640,360]);assert.equal(fitRect(0,1080,0,0,640,640),null);assert.equal(REPLAY_FPS,8);const raw={hidden:false,naturalWidth:1920,naturalHeight:1080},analyzed={hidden:false,width:640,height:480};assert.equal(replayCamera(raw,analyzed).source,raw);assert.equal(replayCamera({...raw,hidden:true},analyzed).source,analyzed);assert.equal(replayCamera({...raw,naturalWidth:0},{...analyzed,hidden:true}),null);console.log("PASS: replay viewport selection and aspect-preserving composition");

const conditioned=recoveryView({...newDemo,belief:{...newDemo.belief,search_region:{...newDemo.belief.search_region,negative_evidence_active:true,heading_xy:[1,0]}}},demoCloud,true);
assert.match(conditioned.detail,/Visible-space exclusion active/);
assert.match(conditioned.detail,/Heading-conditioned/);
const rejectedSpatial=recoveryView({...newDemo,belief:{...newDemo.belief,reason:"no_usable_box_projection",search_region:null,candidates:[]}},demoCloud,true);
assert.equal(rejectedSpatial.target,"Identity visible · position uncertain");
assert.ok(!rejectedSpatial.layers.some(l=>["forecast","candidate-path","search-fill"].includes(l.id)));

const distinct=new ExperimentRecorder(fakeEl);distinct.replay.start=()=>{};distinct.replay.stop=()=>{};
distinct.syncCamera("running",true,{scene_run:"s1",camera_run:"c1"});distinct.syncCamera("off",true,{scene_run:"s1",camera_run:"c1"});
distinct.syncCamera("starting",true,{scene_run:"s2",camera_run:null});distinct.syncCamera("running",true,{scene_run:"s2",camera_run:"c2"});distinct.syncCamera("off",true,{scene_run:"s2",camera_run:"c2"});
assert.deepEqual([...distinct.recordings.values()].map(r=>[r.scene_run,r.camera_run]),[["s1","c1"],["s2","c2"]]);
assert.equal(distinct.canExport,true);assert.equal(distinct.files.length,2);console.log("PASS: archive associates successive recordings with correct camera and scene");

const {executionView}=await load("recovery.js");
const instruction={phase:"moving",run_id:"camera",scene_run:"scene",map_id:"map",grid_id:"grid",candidate:{xy:[1,2],yaw_rad:0,path_xy:[[0,0],[1,2]]}};
const executionCloud={map_id:"map",planning_grid:{grid_id:"grid"}};
const execView=executionView(instruction,executionCloud,"camera","scene",true);
assert.ok(execView.layers.some(l=>l.id==="execution-route"));
assert.ok(execView.layers.some(l=>l.id==="execution-destination"));
assert.equal(executionView(instruction,executionCloud,"other","scene",true),null);
assert.equal(executionView({...instruction,phase:"arrived"},executionCloud,"camera","scene",true),null);
assert.equal(executionView(instruction,executionCloud,"camera","scene",false),null);
console.log("PASS: server execution overlays scoped to active run and map");

const {SegmentIndex}=await load("segments.js");
const segmentIndex=new SegmentIndex(),segmentAnchor={camera_run:"r",capture_ns:100,frame_id:1,replay_s:1};
assert.equal(segmentIndex.start("distractor",null),false);
assert.equal(segmentIndex.start("distractor",segmentAnchor),true);
assert.equal(segmentIndex.start("fov_exit",segmentAnchor),false);
assert.equal(segmentIndex.end({...segmentAnchor,capture_ns:200,frame_id:2,replay_s:2}).complete,true);
assert.equal(segmentIndex.start("distractor",{...segmentAnchor,capture_ns:300}),true);
assert.equal(segmentIndex.end({...segmentAnchor,camera_run:"other"}).complete,false);
assert.equal(segmentIndex.start("active_recovery",segmentAnchor),true);
assert.equal(segmentIndex.end(segmentAnchor,false).complete,false);
assert.deepEqual(segmentIndex.entries.map(v=>v.id),[1,2,3]);
console.log("PASS: repeated scenario labels, nonoverlap, run scoping and incomplete segments");
