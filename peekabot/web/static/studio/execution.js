/** Manual execution is not localization. Retain only the accepted navigation
 * instruction, never the lost-target posterior. Times are host monotonic ns
 * for evidence, UI monotonic ms for timeout and operator event timing.
 */
export const EXECUTION_TIMEOUT_MS=30000;
const finiteXY=p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite);
export function acceptedInstruction(s,cloud,view,p){
 const b=s?.belief,q=b?.candidates?.[0];
 if(p?.status!=="running"||!p.stationary||p.frame_stale||!p.reference_token||!p.run_id||!s?.pose_current||!s.busy||s.stage!=="track"||
    b?.status!=="PREDICTED"||!b.target_uid||b.target_uid!==p.identity?.target_uid||b.episode_id!==p.episode_id||verifiedMatch(p,b.target_uid)||
    b.map_id!==cloud?.map_id||b.planning_grid_id!==cloud?.planning_grid?.grid_id||
    !view?.layers?.some(l=>l.id==="candidate-heading")||!q||!(q.score>0)||!finiteXY(q.xy)||!Number.isFinite(q.yaw_rad)||
    !["translate","rotate"].includes(q.action)||!Array.isArray(q.path_xy)||q.path_xy.length<1||q.path_xy.length>512||!q.path_xy.every(finiteXY)||
    !Number.isFinite(q.arrival_s)||!Number.isFinite(q.length_m))return null;
 const route=JSON.parse(JSON.stringify(q));
 const layers=view.layers.filter(l=>["candidate-path","candidate-heading","candidate-start","resolved-start"].includes(l.id)).map(l=>{
  const colors=new Float32Array(l.colors.length);
  for(let i=0;i<colors.length;i+=3)colors.set([.36,.92,.67],i);
  return {...l,id:"execution-"+l.id.replace("candidate-",""),positions:new Float32Array(l.positions),colors};
 });
 return {candidate:route,layers,scene_run:s.run,map_id:b.map_id,grid_id:b.planning_grid_id,camera_run:p.run_id,
         episode_id:p.episode_id,reference_token:p.reference_token,target_uid:b.target_uid,proposal_frame:b.frame_id,
         proposal_time_ns:b.plan_time_ns??null,search_deadline_ns:b.search_deadline_ns??null};
}
export function verifiedMatch(p,target){
 const i=p?.identity;
 return p?.status==="running"&&!p.frame_stale&&!!p.frame_token&&i?.status==="MATCH"&&
  i.target_uid===target&&i.frame_id===p.frame_id&&i.candidate_track_id!=null&&i.bound_track_id===i.candidate_track_id&&
  (p.tracks||[]).some(t=>t.observed===true&&t.track_id===i.bound_track_id)&&Number.isFinite(p.t_capture_ns);
}
export class ManualRecovery{
 constructor(event=()=>{}){this.event=event;this.active=null;this.result=null;this.serial=0;}
 get moving(){return this.active?.phase==="moving";}
 get awaiting(){return this.active?.phase==="awaiting";}
 get candidate(){return this.moving?this.active.instruction.candidate:null;}
 get layers(){return this.moving?this.active.instruction.layers:[];}
 context(p,a=this.active){const i=a?.instruction;return !!i&&p?.run_id===i.camera_run&&p.episode_id===i.episode_id&&p.reference_token===i.reference_token;}
 begin(instruction,p,now){
  if(!instruction||this.active||p.stationary!==false||!Number.isFinite(p.stationarity_changed_ns)||!this.context(p,{instruction}))return false;
  const id=++this.serial;
  this.active={id,instruction,phase:"moving",departure_ns:p.stationarity_changed_ns,started_ms:now,identity_ns:null,transit_ns:null};
  this.result=null;
  const {layers,...data}=instruction;
  this.event("recovery_departure",{execution_id:id,...data,departure_ns:p.stationarity_changed_ns});
  return true;
 }
 arrive(p,pose,now){
  const a=this.active;
  if(!this.moving||!this.context(p)||p.stationary!==true||!(p.stationarity_changed_ns>a.departure_ns))return false;
  a.phase="awaiting";a.arrival_ns=p.stationarity_changed_ns;a.actual_pose={...pose};a.arrival_ms=now;
  this.event("recovery_arrival",{execution_id:a.id,arrival_ns:a.arrival_ns,departure_ns:a.departure_ns,
    travel_s:(a.arrival_ns-a.departure_ns)/1e9,actual_pose:a.actual_pose,
    goal_error_m:Math.hypot(pose.x-a.instruction.candidate.xy[0],pose.y-a.instruction.candidate.xy[1]),pose_provenance:"operator_assumed"});
  return true;
 }
 tick(now){if(this.active&&now-this.active.started_ms>=EXECUTION_TIMEOUT_MS)this.cancel("execution_timeout");}
 cancel(reason){
  const a=this.active;if(!a)return;
  this.event("recovery_execution_end",{execution_id:a.id,success:false,reason,departure_ns:a.departure_ns,arrival_ns:a.arrival_ns??null,identity_reacquired_ns:a.identity_ns,transit_identity_ns:a.transit_ns});
  this.active=null;this.result={success:false,message:"Execution ended · "+reason.replaceAll("_"," ")};
 }
 observe(p,now){
  this.tick(now);const a=this.active;if(!a)return;
  if(!this.context(p)||p.status!=="running"){this.cancel("camera_or_identity_changed");return;}
  if(p.stationary!==!this.moving){this.cancel("stationarity_changed_outside_execution");return;}
  if(!verifiedMatch(p,a.instruction.target_uid))return;
  if(this.moving&&p.t_capture_ns>a.departure_ns&&a.transit_ns===null){
   a.transit_ns=p.t_capture_ns;
   this.event("recovery_identity_in_transit",{execution_id:a.id,frame_id:p.frame_id,capture_ns:a.transit_ns,spatial_valid:false});
  }
  if(this.awaiting&&p.t_capture_ns>a.arrival_ns&&a.identity_ns===null)this.identity(p.t_capture_ns,p.frame_id,"published_identity");
 }
 identity(ns,frame,source){
  const a=this.active;if(!this.awaiting||a.identity_ns!==null)return;
  a.identity_ns=ns;
  this.event("recovery_identity_reacquired",{execution_id:a.id,capture_ns:ns,frame_id:frame,source,
    since_arrival_s:(ns-a.arrival_ns)/1e9,since_departure_s:(ns-a.departure_ns)/1e9});
 }
 world(s,cloud,view,now){
  this.tick(now);const a=this.active;if(!a)return;
  if(s.run!==a.instruction.scene_run||cloud?.map_id!==a.instruction.map_id||cloud?.planning_grid?.grid_id!==a.instruction.grid_id||s.pipeline_run_id!==a.instruction.camera_run){this.cancel("scene_or_camera_changed");return;}
  const b=s.belief;
  if(!this.awaiting||!s.pose_current||view?.target!=="Observed"||b?.status!=="OBSERVED"||b.measurement_accepted!==true||
     b.target_uid!==a.instruction.target_uid||b.episode_id!==a.instruction.episode_id||!(b.time_ns>a.arrival_ns))return;
  // An accepted spatial observation is independently identity-approved.
  if(a.identity_ns===null)this.identity(b.time_ns,b.frame_id,"accepted_spatial_observation");
  else if(b.time_ns<a.identity_ns){this.event("recovery_identity_timestamp_refined",{execution_id:a.id,previous_ns:a.identity_ns,capture_ns:b.time_ns,frame_id:b.frame_id,source:"earlier_accepted_spatial_observation"});a.identity_ns=b.time_ns;}
  this.event("recovery_execution_end",{execution_id:a.id,success:true,departure_ns:a.departure_ns,arrival_ns:a.arrival_ns,
    identity_reacquired_ns:a.identity_ns,spatial_reacquired_ns:b.time_ns,frame_id:b.frame_id,transit_identity_ns:a.transit_ns,
    total_s:(b.time_ns-a.departure_ns)/1e9,after_arrival_s:(b.time_ns-a.arrival_ns)/1e9});
  this.result={success:true,message:"Target reacquired · "+((b.time_ns-a.departure_ns)/1e9).toFixed(1)+" s from departure"};
  this.active=null;
 }
 label(now){
  const a=this.active;if(!a)return this.result?.message||"";
  const remain=Math.max(0,Math.ceil((EXECUTION_TIMEOUT_MS-(now-a.started_ms))/1000));
  if(this.moving){const q=a.instruction.candidate;return "Executing accepted "+(q.action==="rotate"?"rotation":q.length_m.toFixed(2)+" m route")+" · "+remain+" s · spatial tracking suspended"+(a.transit_ns!==null?" · identity seen in transit":"");}
  return "Arrival confirmed · "+(a.identity_ns!==null?"identity matched; waiting for spatial observation":"waiting for enrolled target")+" · "+remain+" s";
 }
}
