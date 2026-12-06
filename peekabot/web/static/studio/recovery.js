import {voxelOutline} from "./pose.js";
import {motionLayers} from "./motion.js";
/** Read-only adapter for the stabilized, server-validated world-belief contract.
 * Never infer a metric pose, a forecast, or a path from display geometry.
 */
export function recoveryView(s,cloud,online){
  if(!online)return {pose:"—",target:null,recovery:"—",layers:[]};
  const b=s.belief;
  const estimated=cloud?.demo===true&&cloud?.metric===false&&s.pose?.pose_kind==="operator_assumed_stationary";
  const pose=!!(s.pose_current&&s.pose?.map_id&&(cloud?.metric===true||estimated)&&s.pose.map_id===cloud.map_id);
  const result={pose:pose?(estimated?"Assumed":"Validated"):"Unlocalized",target:null,recovery:cloud&&!pose?"Needs pose":"—",layers:[]};
  if(!pose||s.pipeline_status!=="running"||!s.busy||s.stage!=="track"||b?.schema!=="atlas-belief/1"||b.mode!=="live"||b.map_id!==cloud.map_id||(estimated&&(!b.estimated_demo||b.camera_pose_kind!=="operator_assumed_stationary"||!cloud.planning_grid?.grid_id||b.planning_grid_id!==cloud.planning_grid.grid_id)))return result;
  if(!["OBSERVED","PREDICTED"].includes(b.status)||!b.belief){result.target="Unknown";result.recovery="No current belief";return result;}
  result.target=b.status==="OBSERVED"?"Observed":b.prediction_phase==="search_only"?"Uncertain search":"Predicted";
  result.recovery=b.status==="OBSERVED"?"Tracking":b.simulated_robot?.state==="moving"?"Simulating":b.candidates?.length?(b.candidates[0].action==="rotate"?"Rotate in place":"Candidate available"):"Searching";
  result.detail=b.status==="PREDICTED"?(b.planning_reason||"Evaluating viewpoints"):"";
  if(estimated&&b.status==="PREDICTED"&&Number.isFinite(b.search_deadline_ns)&&Number.isFinite(b.time_ns))result.detail+=" · Search remaining "+Math.max(0,(b.search_deadline_ns-b.time_ns)/1e9).toFixed(1)+" s";
  const region=b.search_region,grid=cloud?.planning_grid;
  const visibleRejected=estimated&&b.status==="PREDICTED"&&["innovation_rejected","no_usable_box_projection","no_usable_height_landmark","no_usable_full_body_box","footpoint_proxy_not_enabled_or_clipped"].includes(b.reason);
  if(estimated&&region?.schema==="atlas-search-region/1"&&grid&&Array.isArray(region.runs)&&region.runs.length<=100000){
    const cells=new Set(),p=[],c=[],r=grid.resolution,[ox,oy]=grid.origin,[nx,ny]=grid.shape;
    let valid=true;
    for(const run of region.runs){
      if(!Array.isArray(run)||run.length!==3||!run.every(Number.isSafeInteger)){valid=false;break;}
      const [x,a,z]=run;
      if(x<0||x>=nx||a<0||z>ny||z<=a){valid=false;break;}
      for(let y=a;y<z;y++){cells.add(x*ny+y);if(cells.size>250000){valid=false;break;}}
      if(!valid)break;
    }
    if(valid){
      const edge=(a,b)=>{p.push(ox+a[0]*r,oy+a[1]*r,.055,ox+b[0]*r,oy+b[1]*r,.055);c.push(1,.67,.18,1,.67,.18);};
      for(const i of cells){const x=Math.floor(i/ny),y=i%ny;
        if(x===0||!cells.has((x-1)*ny+y))edge([x,y],[x,y+1]);
        if(x===nx-1||!cells.has((x+1)*ny+y))edge([x+1,y],[x+1,y+1]);
        if(y===0||!cells.has(x*ny+y-1))edge([x,y],[x+1,y]);
        if(y===ny-1||!cells.has(x*ny+y+1))edge([x,y+1],[x+1,y+1]);
      }
      if(p.length){const fill=[],rgb=[];for(const i of cells){const x=Math.floor(i/ny),y=i%ny,X=ox+x*r,Y=oy+y*r,z=.045;fill.push(X,Y,z,X+r,Y,z,X+r,Y+r,z,X,Y,z,X+r,Y+r,z,X,Y+r,z);for(let j=0;j<6;j++)rgb.push(1,.60,.14);}result.layers.push({id:"search-fill",primitive:"triangles",opacity:.35,positions:new Float32Array(fill),colors:new Float32Array(rgb)});result.layers.push({id:"search-region",positions:new Float32Array(p),colors:new Float32Array(c)});result.region=true;}
      if(Number.isFinite(region.area_m2)&&Number.isFinite(region.supported_prior_mass))result.detail="Conditional region "+region.area_m2.toFixed(2)+" m² · supported prior "+Math.round(region.supported_prior_mass*100)+"% · "+(region.negative_evidence_active?"Visible-space exclusion active · ":"")+(region.heading_xy?"Heading-conditioned · ":"")+result.detail;
    }
  }
  const finiteXY=v=>Array.isArray(v)&&v.length>=2&&Number.isFinite(v[0])&&Number.isFinite(v[1]);
  // Lines are on the scene ground plane; demo overlays are estimates, not validated measurements.
  const layer=(id,pts,col)=>{
    const p=[],c=[];
    if(!Array.isArray(pts)||pts.length>512||!pts.every(finiteXY))return;
    for(let i=1;i<pts.length;i++){p.push(pts[i-1][0],pts[i-1][1],.02,pts[i][0],pts[i][1],.02);c.push(...col,...col);}
    if(p.length)result.layers.push({id,positions:new Float32Array(p),colors:new Float32Array(c)});
  };
  const ring=(p,rad)=>Array.from({length:25},(_,i)=>[p[0]+rad*Math.cos(i*Math.PI/12),p[1]+rad*Math.sin(i*Math.PI/12)]);
  const arrow=(p,yaw,len=.30,wing=.11)=>{const tip=[p[0]+len*Math.cos(yaw),p[1]+len*Math.sin(yaw)],back=[tip[0]-.12*Math.cos(yaw),tip[1]-.12*Math.sin(yaw)];return [p,tip,[back[0]-wing*Math.sin(yaw),back[1]+wing*Math.cos(yaw)],tip,[back[0]+wing*Math.sin(yaw),back[1]-wing*Math.cos(yaw)]];};
  const segments=(id,parts,col,z=.09)=>{const p=[],c=[];for(const [a,b] of parts){if(!finiteXY(a)||!finiteXY(b))continue;p.push(a[0],a[1],z,b[0],b[1],z);c.push(...col,...col);}if(p.length)result.layers.push({id,positions:new Float32Array(p),colors:new Float32Array(c)});};
  const pairs=pts=>pts.slice(1).map((p,i)=>[pts[i],p]);
  const movement=motionLayers(b.motion_diagnostics,s.pose?.target_height_m,b.time_ns);
  result.layers.push(...movement.layers);result.motionDetail=movement.detail;
  if(!b.motion_diagnostics)layer("observed-trail",(b.observed_filter_trail||[]).map(p=>p.xy),[.88,.9,.91]);
  const marker=estimated&&b.status==="PREDICTED"&&b.search_policy==="map_conditioned"?b.search_region?.peak_xy:b.belief.mean;
  if(finiteXY(marker)&&!(b.status==="OBSERVED"&&movement.layers.some(l=>l.id==="person-locator"))){const [x,y]=marker;layer("target-marker",[[x-.09,y],[x+.09,y],[x,y],[x,y-.09],[x,y+.09]],b.status==="OBSERVED"?[.88,.9,.91]:[.83,.70,.49]);}
  if(visibleRejected){result.target="Identity visible · position uncertain";result.recovery="Waiting for usable spatial measurement";result.detail="Identity matched; spatial measurement rejected. No occlusion search.";return result;}
  if(b.status==="PREDICTED"){
    const v=b.belief,m=v.mean,r=v.ellipse95_m,a=v.angle_rad;
    if(estimated&&b.search_policy==="map_conditioned"&&!result.region)result.detail="No map-supported target region · "+result.detail;
    if(!result.region&&b.search_policy!=="map_conditioned"&&finiteXY(m)&&finiteXY(r)&&r[0]>=0&&r[1]>=0&&Number.isFinite(a)){
      const pts=Array.from({length:65},(_,i)=>{const t=i*Math.PI/32,x=r[0]*Math.cos(t),y=r[1]*Math.sin(t);return [m[0]+x*Math.cos(a)-y*Math.sin(a),m[1]+x*Math.sin(a)+y*Math.cos(a)];});
      layer("uncertainty",pts,[.83,.70,.49]);
    }
    const occluder=estimated?voxelOutline(b.occluder):null;if(occluder){result.layers.push({id:"occluding-voxel",...occluder});result.occlusion="Mapped blocker (hypothesis)";}else if(estimated)result.occlusion="No mapped blocker established";
    if(b.prediction_phase==="short_term"){
      const pts=(b.predicted_trajectory||[]).slice(0,64).map(p=>p.xy).filter(finiteXY),dashes=[];
      for(const [a,b] of pairs(pts)){const dist=Math.hypot(b[0]-a[0],b[1]-a[1]),n=Math.min(64,Math.max(1,Math.ceil(dist/.08)));for(let i=0;i<n;i+=2){const at=t=>[a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t];dashes.push([at(i/n),at(Math.min(1,(i+1)/n))]);}}
      segments("forecast",dashes,[.76,.54,1],.10);
    }
    if(b.simulated_robot?.state==="moving")layer("simulated-path",b.simulated_robot.path_xy,[.55,.64,.71]);
    else if(b.candidates?.[0]?.score>0){
      const q=b.candidates[0];layer("candidate-path",q.path_xy,[.10,.80,1]);
      if(Number.isFinite(q.length_m)&&Number.isFinite(q.arrival_s)){
        const gain=Number.isFinite(q.visibility_gain)?" · +"+Math.round(100*q.visibility_gain)+" pp "+(q.visibility_policy==="body_detectability_proxy"?"detectability proxy":q.visibility_heights_m?.length>1?"body visibility":"visibility"):"";
        result.detail=(q.action==="rotate"?"Rotate in place":q.length_m.toFixed(2)+" m route")+" · "+q.arrival_s.toFixed(1)+" s"+gain+(result.detail?" · "+result.detail:"");
      }
      if(q.action==="translate"&&Number.isFinite(q.start_resolution_offset_m)&&q.start_resolution_offset_m>0&&finiteXY(q.resolved_walking_start_xy)){
        const [x,y]=q.resolved_walking_start_xy;
        layer("resolved-start",[[x-.07,y],[x+.07,y],[x,y],[x,y-.07],[x,y+.07]],[.42,.80,1]);
        result.detail+=" · Start adjusted "+(q.start_resolution_offset_m*100).toFixed(1)+" cm (manual pickup; not planned)";
      }
      if(finiteXY(q.xy)&&Number.isFinite(q.yaw_rad)){const color=[.10,.80,1];segments("candidate-heading",[...pairs(ring(q.xy,.12)),...pairs(arrow(q.xy,q.yaw_rad,.34,.09))],color,.12);if(q.action==="translate"&&finiteXY(q.path_xy?.[0]))segments("candidate-start",pairs(ring(q.path_xy[0],.07)),color,.08);}
    }
  }
  return result;
}
export function renderRecovery(scene,view){
  const ids=["execution-route","execution-destination","motion-trail","person-locator","motion-measurement","motion-forecast","forecast-error","live-motion-trail","live-person-locator","live-motion-measurement","live-motion-forecast","live-forecast-error","search-fill","search-region","observed-trail","target-marker","uncertainty","forecast","simulated-path","candidate-path","candidate-heading","candidate-start","resolved-start","occluding-voxel","live-search-fill","live-search-region","live-uncertainty","live-target-marker","live-observed-trail","live-forecast"];
  for(const id of ids){const l=view.layers.find(x=>x.id===id);if(l)scene.setLayer(id,l);else scene.removeLayer(id);}
}

/** The pinned proposal is presentation-only; current belief remains independent. */
export function demoPresentation(pinned,live,showLive){
 if(!pinned)return live;
 const layers=[...pinned.view.layers];
 if(showLive){
   for(const l of live.layers.filter(x=>["search-fill","search-region","uncertainty","target-marker","observed-trail","forecast","motion-trail","person-locator","motion-measurement","motion-forecast","forecast-error"].includes(x.id))){
     const colors=new Float32Array(l.colors.length);
     for(let i=0;i<colors.length;i+=3)colors.set([.40,.80,.69],i);
     const positions=new Float32Array(l.positions);
     for(let i=2;i<positions.length;i+=3)positions[i]+=.045;
     layers.push({...l,id:"live-"+l.id,colors,positions,...(l.primitive==="triangles"?{opacity:.18}:{})});
   }
 }
 return {...pinned.view,layers,recovery:"Proposal pinned",detail:"Pinned at frame "+pinned.frame+" · "+pinned.view.detail+" · Live: "+(live.target||"no current spatial belief")};
}

/** Accepted execution instruction; never mix it with live spatial predictions. */
export function executionView(r,cloud,run,sceneRun,online){
 if(!online||r?.phase!=="moving"||r.run_id!==run||r.scene_run!==sceneRun||r.map_id!==cloud?.map_id||r.grid_id!==cloud?.planning_grid?.grid_id)return null;
 const q=r.candidate, valid=p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite);
 if(!q||!valid(q.xy)||!Number.isFinite(q.yaw_rad))return null;
 const color=[.35,.85,.55], layers=[], line=(id,points)=>{
  const positions=[],colors=[];for(let i=1;i<points.length;i++){positions.push(...points[i-1],.10,...points[i],.10);colors.push(...color,...color);}
  if(positions.length)layers.push({id,positions:new Float32Array(positions),colors:new Float32Array(colors)});
 };
 if(Array.isArray(q.path_xy)&&q.path_xy.length<=512&&q.path_xy.every(valid))line("execution-route",q.path_xy);
 const [x,y]=q.xy,a=q.yaw_rad;
 line("execution-destination",[[x-.12,y],[x+.12,y],[x,y],[x,y-.12],[x,y+.12],[x,y],[x+.35*Math.cos(a),y+.35*Math.sin(a)]]);
 return {pose:"Moving",target:null,recovery:"Executing accepted route",detail:"Execution instruction · frozen destination and route · spatial estimation suspended. Confirm actual pose after arrival.",layers};
}
